"""Envoie un MP à Lison (SMA) via un bot Zoho Cliq

Config env dans un fichier hors-repo (par défaut ~/.config/d4g/zoho-cliq.env):
CLIQ_DOMAIN=cliq.zoho.eu
CLIQ_BOT=<nom du bot>
CLIQ_ZAPIKEY=<token webhook>

Usage:
python3 lab/94-alerte-zoho-cliq/src/send_alert.py "1, 2 test"

Les appels passent par curl comme les scripts de nocodb/schema/.
"""

import json
import os
import subprocess
import sys

ENV_FILE = os.environ.get(
    "CLIQ_ENV", os.path.expanduser("~/.config/d4g/zoho-cliq.env")
)
MAX_CHARS = 5000


def read_env(path):
    env = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def send(text, env):
    url = f"https://{env['CLIQ_DOMAIN']}/api/v2/bots/{env['CLIQ_BOT']}/message"
    cmd = [
        "curl", "-s", "-w", "\n%{http_code}", "-X", "POST",
        f"{url}?zapikey={env['CLIQ_ZAPIKEY']}",
        "-H", "Content-Type: application/json",
        "--data-binary", json.dumps({"text": text}),
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    body, code = out.rsplit("\n", 1)
    return int(code), body


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: send_alert.py "<text>"')
    text = sys.argv[1]
    if len(text) > MAX_CHARS:
        sys.exit(f"texte trop long: {MAX_CHARS} caractères maximum")
    code, body = send(text, read_env(ENV_FILE))
    if code >= 400:
        sys.exit(f"HTTP {code} : {body[:500]}")
    nb = len(json.loads(body or "{}").get("user_ids", []))
    print(f"HTTP {code} : message remis à {nb} utilisateur-ice(s)")


if __name__ == "__main__":
    main()
