"""Google actualités : reconnaissance des liens news.google.com et
résolution vers l'URL de l'article.

Les liens RSS de Google n'exposent plus l'URL cible en clair (format
chiffré « AU_yq... » depuis 2024). Les anciens liens « CBMi... » se
décodent hors ligne en base64 (decoder_url_google, chemin rapide) ;
les autres demandent une lecture de la page /rss/articles/{id} par
article pour sa signature (data-n-a-sg / data-n-a-ts, signature_google), puis
UNE requête « batchexecute » par flux et par passage pour toutes les
entrées (requete_batchexecute). Méthode réimplantée en bibliothèque
standard d'après le paquet googlenewsdecoder (licence MIT)."""

import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from commun.urls import est_hote_google_news
from polling.outils import HEADERS_PAGE, est_url_article
from polling.parametres import CONFIG

_GN_BATCH_URL = ("https://news.google.com/_/DotsSplashUi/data/"
                 "batchexecute")
_GN_CTX = [
    ["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1,
     None, None, None, None, None, 0, 1],
    "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0,
]


def est_flux_google_news(url):
    """True si l'URL est un flux RSS Google actualités (recherche
    ou thème). Aucune colonne dédiée dans flux : le poller le
    déduit de l'URL news.google.*/rss (aussi /news/rss
    et les domaines nationaux)."""
    p = urllib.parse.urlsplit(url or "")
    chemin = p.path or ""
    return est_hote_google_news(p.hostname) and (
        chemin.startswith(("/rss", "/news/rss")))


def edition_francaise(url):
    """True si l'URL d'un flux Google actualités demande l'édition
    France en français (paramètres hl=fr, gl=FR et ceid=FR:fr) : Google
    y met en avant la presse française, et beaucoup moins de médias
    belges, suisses ou canadiens. Sans ces paramètres, l'édition dépend
    de la machine qui interroge le flux."""
    params = urllib.parse.parse_qs(urllib.parse.urlsplit(url or "").query)
    return (params.get("gl", [""])[0].upper() == "FR"
            and params.get("ceid", [""])[0].upper() == "FR:FR"
            and params.get("hl", [""])[0].lower().startswith("fr"))


def est_lien_google(url):
    """True si l'URL est un lien de REDIRECTION Google
    actualités (…/rss/articles/…, …/read/…) et non l'article : une
    telle URL ne doit jamais être scrapée (on obtiendrait la page
    « Google Actualités », pas l'article)."""
    return identifiant_article_google((url or "").strip()) is not None


def identifiant_article_google(lien):
    """Id d'article google (segment après articles/ ou read/), ou
    None si le lien n'est pas un lien de redirection google."""
    try:
        p = urllib.parse.urlsplit(lien)
        seg = (p.path or "").split("/")
        if (est_hote_google_news(p.hostname) and len(seg) > 1
                and seg[-2] in ("articles", "read") and seg[-1]):
            return seg[-1]
    except ValueError:              # URL mal formée
        return None
    return None


def decoder_url_google(lien):
    """Anciens liens google (CBMi...) : l'URL cible est en clair
    dans le segment base64. Retourne '' si non décodable."""
    m = re.search(r"/(?:rss/)?(?:articles|read)/([A-Za-z0-9_-]{20,})",
                  lien or "")
    if not m:
        return ""
    seg = m.group(1)
    try:
        brut = base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4))
    except ValueError:              # base64 invalide (binascii.Error)
        return ""
    m2 = re.search(rb"https?://[!-~]+", brut)
    if not m2:
        return ""
    u = m2.group(0).decode("ascii", "replace")
    return u.split("\\")[0].rstrip("'\"")


def signature_google(art_id, lien):
    """GET /rss/articles/{id} : retourne (signature, timestamp)
    lus dans les attributs data-n-a-sg / data-n-a-ts, sinon None.
    ATTENTION : la page fait ~600 Ko et ces attributs sont vers la
    FIN du HTML ; on lit donc en flux (paquets de 64 Ko, 2 Mo max)
    avec arrêt dès que les deux attributs sont trouvés."""
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(lien).query)
    hl = urllib.parse.quote((q.get("hl") or ["fr"])[0], safe="")
    gl = urllib.parse.quote((q.get("gl") or ["FR"])[0], safe="")
    ceid = urllib.parse.quote((q.get("ceid") or ["FR:fr"])[0], safe="")
    page = (f"https://news.google.com/rss/articles/{art_id}"
            f"?hl={hl}&gl={gl}&ceid={ceid}")
    sg_re = re.compile(rb'data-n-a-sg="([^"]+)"')
    ts_re = re.compile(rb'data-n-a-ts="([^"]+)"')
    tampon = b""
    try:
        req = urllib.request.Request(page, headers=HEADERS_PAGE)
        with urllib.request.urlopen(
                req, timeout=CONFIG["timeout_http"]) as rep:
            while len(tampon) < 2 * 1024 * 1024:
                morceau = rep.read(65536)
                if not morceau:
                    break
                tampon += morceau
                if (sg_re.search(tampon) is not None
                        and ts_re.search(tampon) is not None):
                    break
    except Exception:  # noqa: BLE001 (réseau ou réponse Google imprévisible : lien non résolu)
        return None
    m_sg = sg_re.search(tampon)
    m_ts = ts_re.search(tampon)
    if m_sg and m_ts:
        return (m_sg.group(1).decode("ascii", "replace"),
                m_ts.group(1).decode("ascii", "replace"))
    return None


def requete_batchexecute(items):
    """1 POST batchexecute pour toutes les entrées d'un flux.
    items = [(index_entree, art_id, timestamp, signature)] ;
    retourne {index_en_chaine: url_finale}."""
    envelopes = []
    for req_id, art_id, ts, sig in items:
        inner = ["garturlreq", _GN_CTX, art_id,
                 int(ts) if str(ts).isdigit() else ts, sig]
        envelopes.append(["Fbv4je",
                          json.dumps(inner, separators=(",", ":")),
                          None, str(req_id)])
    corps = ("f.req=" + urllib.parse.quote(
        json.dumps([envelopes], separators=(",", ":"))))
    try:
        req = urllib.request.Request(
            _GN_BATCH_URL,
            data=corps.encode("utf-8"),
            headers=dict(
                HEADERS_PAGE,
                **{"Content-Type": "application/x-www-form-urlencoded;"
                   "charset=UTF-8"}))
        with urllib.request.urlopen(
                req, timeout=CONFIG["timeout_http"]) as rep:
            texte = rep.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 (réseau ou réponse Google imprévisible : lien non résolu)
        return {}
    body = texte
    if "\n\n" in body:
        body = body.split("\n\n", 1)[1]
    body = body.lstrip()
    if body.startswith(")]}'"):
        body = body.split("\n", 1)[1] if "\n" in body else body[4:]
        body = body.lstrip()
    try:
        rows = json.loads(body)
    except ValueError:              # réponse qui n'est pas du JSON
        return {}
    paires = {}
    for row in rows:
        if not (isinstance(row, list) and len(row) >= 3):
            continue
        payload = row[2]
        if row[0] == "wrb.fr" or (len(row) > 1 and row[1] == "Fbv4je"):
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except ValueError:
                    continue
            if (isinstance(payload, list) and payload
                    and payload[0] == "garturlres"):
                rid = None
                for cell in reversed(row[3:]):
                    if cell is not None:
                        rid = str(cell)
                        break
                paires[rid] = payload[1]
    return paires


def resoudre_lien_google(lien):
    """URL finale d'UN lien de redirection Google
    (décodage hors ligne des anciens liens, sinon signature + un
    POST batchexecute), ou '' si non résolu."""
    u = decoder_url_google(lien)
    if u and not est_hote_google_news(urllib.parse.urlsplit(u).hostname):
        return u
    art_id = identifiant_article_google(lien)
    if not art_id:
        return ""
    params = signature_google(art_id, lien)
    if not params:
        return ""
    u = (requete_batchexecute([(0, art_id, params[1], params[0])]).get("0")
         or "").strip()
    if u.startswith("http") and not est_hote_google_news(
            urllib.parse.urlsplit(u).hostname):
        return u
    return ""


def resoudre_liens_google(resultat):
    """Résout les liens de redirection Google des entrées d'un flux
    déjà lu (voir lire_google_news) ; les entrées non résolues sont
    retirées. Appelée aussi pour un flux RSS ordinaire dont
    les liens sont des liens Google (flux Google déclaré sous une
    autre forme d'URL)."""
    cfg_gn = CONFIG.get("google_news", {})
    entrees = resultat["entrees"]
    if not cfg_gn.get("activer", True):
        # résolution désactivée : les liens google entrent
        # tels quels (url_origine = lien google), repérés et résolus
        # plus tard (corriger_presources_google.py)
        for e in entrees:
            if identifiant_article_google((e.get("lien") or "").strip()):
                e["lien_google"] = e["lien"].strip()
        resultat["avertissement"] = ("résolution google désactivée "
                                     "(google_news.activer = False)")
        return resultat
    # URL non articles : écartées AVANT résolution (économise
    # les appels réseau) ; integrer_resultat refiltre après résolution
    entrees = [e for e in entrees
               if not (e.get("lien") or "").strip()
               or est_url_article(e.get("lien") or "")]
    # l'URL de redirection google est conservée (lien_google,
    # écrit dans url_origine) : url_page restera l'URL FINALE (la cible)
    for i, e in enumerate(entrees):
        lien = (e.get("lien") or "").strip()
        if identifiant_article_google(lien):
            entrees[i]["lien_google"] = lien
    a_resoudre = []      # (index_entree, art_id, lien_google)
    for i, e in enumerate(entrees):
        lien = (e.get("lien") or "").strip()
        art_id = identifiant_article_google(lien)
        if art_id is None:
            continue                      # lien direct : rien à faire
        u = decoder_url_google(lien)       # anciens liens CBMi
        if u:
            entrees[i]["lien"] = u
            continue
        a_resoudre.append((i, art_id, lien))
    delai = max(0.0, cfg_gn.get("delai_resolution_s", 0.5))
    plafond = cfg_gn.get("max_a_resoudre_par_passage", 60)
    trop = len(a_resoudre) - plafond
    if trop > 0:
        a_resoudre = a_resoudre[:plafond]
    items = []
    for i, art_id, lien in a_resoudre:
        if items:
            time.sleep(delai)
        params = signature_google(art_id, lien)
        if params:
            # (index, art_id, timestamp, signature)
            items.append((i, art_id, params[1], params[0]))
    paires = requete_batchexecute(items) if items else {}
    non_resolues = 0
    for i, _art_id, _lien in a_resoudre:
        u = (paires.get(str(i)) or "").strip()
        hote = urllib.parse.urlsplit(u).hostname or ""
        if u.startswith("http") and not est_hote_google_news(hote):
            entrees[i]["lien"] = u
        else:
            non_resolues += 1
    if trop > 0:
        non_resolues += trop
    if non_resolues:
        resultat["avertissement"] = (
            f"{non_resolues} lien(s) google non résolu(s) ou hors "
            f"quota, ignorés ce passage (retentés au suivant)")
    # seules les entrées à URL FINALE entrent en base
    resultat["entrees"] = [
        e for e in entrees if not identifiant_article_google(e.get("lien") or "")]
    return resultat
