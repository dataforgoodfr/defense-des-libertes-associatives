"""Tests du client HTTP du diagnostic d'accès aux médias
(src/diagnostic/tester_acces_media.py, bibliothèque standard) : sur un
petit serveur local, réponse 200 avec cookie conservé, redirection
suivie ou non, erreur 404 lue comme une réponse, connexion refusée."""

import http.server
import threading
import unittest

from diagnostic import tester_acces_media as T


class _Serveur(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/redirection":
            self.send_response(301)
            self.send_header("Location", "/page")
            self.end_headers()
        elif self.path == "/page":
            self.send_response(200)
            self.send_header("Set-Cookie", "sid=1")
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html>bonjour</html>")
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"absent")


class TestClientHttp(unittest.TestCase):

    def setUp(self):
        self.serveur = http.server.HTTPServer(("127.0.0.1", 0), _Serveur)
        self.base = f"http://127.0.0.1:{self.serveur.server_port}"
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        self.client = T.ClientHttp("test", timeout=5, delay=0)

    def tearDown(self):
        self.serveur.shutdown()
        self.serveur.server_close()

    def test_reponses(self):
        r = self.client.get(self.base + "/page")
        self.assertEqual((r.status, r.text, r.cookies), (200, "<html>bonjour</html>", ["sid"]))
        r = self.client.get(self.base + "/redirection")
        self.assertEqual((r.status, r.final_url), (200, self.base + "/page"))
        r = self.client.get(self.base + "/redirection", allow_redirects=False)
        self.assertEqual((r.status, r.headers.get("location")), (301, "/page"))
        r = self.client.get(self.base + "/absent")
        self.assertEqual((r.status, r.text, r.error), (404, "absent", ""))

    def test_connexion_refusee(self):
        self.serveur.shutdown()
        self.serveur.server_close()
        r = self.client.get(self.base + "/page")
        self.assertEqual(r.status, 0)
        self.assertIn("URLError", r.error)
        self.serveur = http.server.HTTPServer(("127.0.0.1", 0), _Serveur)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()


if __name__ == "__main__":
    unittest.main()
