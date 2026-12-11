"""Thin client for the NocoDB v2 REST API, shared by the scripts of this folder.

Settings are read from nocodb/.env (git-ignored), or from the file named by the NOCODB_ENV variable:
    NOCODB_URL=http://localhost:8080
    NOCODB_TOKEN=...

Calls go through curl because some Python builds ship without a CA bundle.
"""
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

NOCODB = Path(__file__).resolve().parent.parent
ENV = Path(os.environ.get("NOCODB_ENV", NOCODB / ".env"))


class ApiError(Exception):
    pass


def norm(s):
    """Accent-, case- and punctuation-insensitive key."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def read_env(path):
    env = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


class Client:
    def __init__(self):
        env = read_env(ENV)
        self.url = env["NOCODB_URL"].rstrip("/")
        self.token = env["NOCODB_TOKEN"]

    def _call(self, method, path, body=None):
        cmd = ["curl", "-s", "-w", "\n%{http_code}", "-X", method, self.url + path,
               "-H", f"xc-token: {self.token}", "-H", "Content-Type: application/json"]
        if body is not None:
            cmd += ["--data-binary", json.dumps(body)]
        out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        txt, code = out.rsplit("\n", 1)
        if int(code) >= 400:
            raise ApiError(f"{method} {path} -> HTTP {code}: {txt[:500]}")
        return json.loads(txt) if txt else None

    def get(self, path):
        return self._call("GET", path)

    def write(self, method, path, body, desc):
        result = self._call(method, path, body)
        print(f"  [done] {desc}")
        return result

    def columns(self, table_id):
        return [c for c in self.get(f"/api/v2/meta/tables/{table_id}")["columns"] if not c.get("system")]
