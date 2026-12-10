"""Écoute du clavier pendant la boucle du poller (touches du menu)."""

import os
import sys

from polling.outils import log


def vider_tampon_entree():
    """Jette les caractères tapés trop vite (sans effet sous Windows)."""
    try:
        import termios
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:  # noqa: BLE001 (terminal sans contrôle clavier : menu désactivé)
        pass


def ecouter_clavier(touches, arret_thread):
    """Écoute des touches du menu : r/a/s/h/o/u ; Windows :
    msvcrt, POSIX : cbreak sans écho ; sort silencieusement si le
    terminal ne permet pas la lecture touche par touche."""
    def traiter(touche):
        cible = touches.get(touche)
        if cible:
            cible[0].set()
            log(f"  [TOUCHE {touche}] reçue : {cible[1]}")

    try:
        if os.name == "nt":
            import msvcrt
            while not arret_thread.is_set():
                if msvcrt.kbhit():
                    traiter(msvcrt.getwch().lower())
                arret_thread.wait(0.2)
            return
        import select
        import termios
        import tty
        ancien = None
        try:
            ancien = termios.tcgetattr(sys.stdin)
            tty.setcbreak(sys.stdin)
            attribs = termios.tcgetattr(sys.stdin)
            if hasattr(termios, "ECHO"):
                attribs[3] = attribs[3] & ~termios.ECHO
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, attribs)
            while not arret_thread.is_set():
                pret, _, _ = select.select([sys.stdin], [], [], 0.2)
                if not pret:
                    continue
                traiter(sys.stdin.read(1).lower())
        finally:
            if ancien is not None:
                try:
                    termios.tcsetattr(sys.stdin, termios.TCSADRAIN,
                                      ancien)
                except termios.error:
                    pass
    except Exception:  # noqa: BLE001 (terminal sans contrôle clavier : menu désactivé)
        pass
