"""
lire_pdf.py — texte d'un PDF d'acte (BROUILLON)
==============================================
Télécharge un PDF dans outputs/exploration/pdf/ et en affiche le texte
avec pdftotext (outil externe de Poppler, s'il est installé : il n'existe
pas d'extraction de texte PDF dans la bibliothèque standard).

Un PDF scanné (image sans couche texte) donne un texte vide ou presque :
c'était le cas des comptes rendus des décisions du maire de Vierzon. Il
faudrait alors un OCR (question ouverte : specs § 10.6, itération 3).

Brouillon d'exploration : sans test.

Usage, depuis lab/28-deliberations-municipales/ :
    uv run python src/exploration/brouillons/lire_pdf.py URL_DU_PDF [--motif REGEX]
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import urllib.parse
import urllib.request

DOSSIER_TRAVAIL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
AGENT = "lab-dfg-deliberations/0.1 (exploration open data)"


def main():
    p = argparse.ArgumentParser(description="Texte d'un PDF d'acte (brouillon).")
    p.add_argument("url")
    p.add_argument("--motif", default="", help="n'afficher que les lignes qui correspondent (insensible à la casse)")
    args = p.parse_args()

    dossier = os.path.join(DOSSIER_TRAVAIL, "outputs", "exploration", "pdf")
    os.makedirs(dossier, exist_ok=True)
    # nom court tiré de l'URL : certaines URL contiennent des espaces ou sont très longues
    chemin = os.path.join(dossier, hashlib.sha1(args.url.encode("utf-8")).hexdigest()[:16] + ".pdf")
    if not os.path.exists(chemin):
        requete = urllib.request.Request(urllib.parse.quote(args.url, safe=":/?=&%"), headers={"User-Agent": AGENT})
        with urllib.request.urlopen(requete, timeout=120) as r, open(chemin, "wb") as f:
            f.write(r.read())
    print(f"PDF : {chemin} ({os.path.getsize(chemin)} octets)")

    outil = shutil.which("pdftotext")
    if not outil:
        print("pdftotext introuvable : installer Poppler pour lire le texte.")
        return
    texte = subprocess.run([outil, "-layout", "-enc", "UTF-8", chemin, "-"], capture_output=True,
                           check=False).stdout.decode("utf-8", errors="replace")
    lignes = [ligne for ligne in texte.splitlines() if ligne.strip()]
    print(f"{len(lignes)} lignes de texte" + (" : PDF probablement scanné (OCR nécessaire)" if len(lignes) < 20 else ""))
    for ligne in lignes:
        if not args.motif or re.search(args.motif, ligne, re.I):
            print(ligne)


if __name__ == "__main__":
    main()
