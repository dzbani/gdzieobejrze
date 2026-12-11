"""Baza tytułów: pełna w data.json, a w index.html tylko to, co widać na starcie (blok id="home").

Dzięki temu strona główna pokazuje liczby, kafelki, nowości i TOP 10 od razu,
a pełny katalog (kilka MB) doczytuje się w tle.
"""
import datetime, hashlib, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
DATA = os.path.join(ROOT, "data.json")
HOME_RE = re.compile(r'<script type="application/json" id="boot">.*?</script>', re.S)


def read_db():
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def home_block(db, version):
    """Liczby i wiersze potrzebne do pierwszego ekranu."""
    latest = max((r["a"] for r in db if r.get("a")), default=None)
    since = (datetime.date.fromisoformat(latest) - datetime.timedelta(days=7)).isoformat() if latest else None
    plats = {}
    countries = set()
    for r in db:
        for p in r["p"]:
            n = plats.setdefault(p, [0, 0])
            n[0] += 1
            n[1] += r["typ"] == "serial"
        if r.get("c"):
            countries.update(r["c"].split(" / "))
    return {
        "v": version,
        "total": len(db),
        "series": sum(r["typ"] == "serial" for r in db),
        "rated": sum(r.get("r") is not None for r in db),
        "noCountry": sum(not r.get("c") for r in db),
        "countries": len(countries),
        "plats": plats,
        "rows": [r for r in db if "k" in r or r.get("kp") or (since and r.get("a", "") > since)],
    }


def write_db(db, html):
    """Zapisuje data.json i zwraca index.html z odświeżonym blokiem startowym."""
    blob = _dumps(db)
    with open(DATA, "w", encoding="utf-8", newline="") as f:
        f.write(blob)
    version = hashlib.md5(blob.encode("utf-8")).hexdigest()[:8]
    home = _dumps(home_block(db, version)).replace("</", "<\\/")
    html, n = HOME_RE.subn(lambda m: '<script type="application/json" id="boot">' + home + "</script>", html, count=1)
    assert n == 1, "brak bloku id=boot w index.html"
    return html
