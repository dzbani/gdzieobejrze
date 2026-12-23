"""Uzupełnia brakujące numery Filmwebu (pole fw) z Wikidata: IMDb (P345) -> Filmweb (P5032).

Dzięki numerowi link z tytułu prowadzi prosto na stronę tytułu zamiast do wyszukiwarki.
To tylko dodatek: błąd lub powolność Wikidata nie może zatrzymać aktualizacji bazy.
Odpowiedzi (także „brak”) są pamiętane w .cache/filmweb.json; braki sprawdzane ponownie po 30 dniach.
Uruchomiony samodzielnie uzupełnia od razu data.json (bez limitu czasu).
"""
import datetime, json, os, re, time, urllib.parse, urllib.request

import catalog

CACHE = os.path.join(os.environ.get("DATA_DIR") or os.path.join(catalog.ROOT, ".cache"), "filmweb.json")
REJECTED = os.path.join(catalog.ROOT, "fw_odrzucone.json")
BATCH = 200
RETRY_DAYS = 30
PAUSE = 5


def _query(ids):
    sparql = 'SELECT ?i ?f WHERE { VALUES ?i {%s} ?x wdt:P345 ?i; wdt:P5032 ?f. }' % " ".join('"%s"' % i for i in ids)
    req = urllib.request.Request(
        "https://query.wikidata.org/sparql",
        data=urllib.parse.urlencode({"query": sparql, "format": "json"}).encode(),
        headers={"User-Agent": "GdzieObejrze-catalog/1.0 (https://gdzieobejrze.pl)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        found = {}
        for b in json.load(resp)["results"]["bindings"]:
            found.setdefault(b["i"]["value"], set()).add(b["f"]["value"])
    return found


def fill(rows, budget=60):
    """Dopisuje fw do wierszy, którym go brakuje. budget: ile sekund wolno pytać Wikidata (None = bez limitu)."""
    today = datetime.date.today()
    try:
        with open(CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    stale = (today - datetime.timedelta(days=RETRY_DAYS)).isoformat()
    missing = [r for r in rows if not r.get("fw") and re.fullmatch(r"tt\d+", r.get("imdb") or "")]
    missing.sort(key=lambda r: r.get("a") or "", reverse=True)  # najpierw nowości
    ask = list(dict.fromkeys(
        r["imdb"] for r in missing
        if r["imdb"] not in cache or (not cache[r["imdb"]]["fw"] and cache[r["imdb"]]["d"] < stale)))
    start, failed, asked = time.monotonic(), 0, 0
    for k in range(0, len(ask), BATCH):
        if failed >= 3 or (budget is not None and time.monotonic() - start > budget):
            break
        if k:
            time.sleep(PAUSE)  # Wikidata odcina (429) przy zapytaniach jedno po drugim
        part = ask[k:k + BATCH]
        try:
            found = _query(part)
        except Exception as e:
            failed += 1
            print("Filmweb: Wikidata nie odpowiada:", e)
            time.sleep(30 if getattr(e, "code", 0) == 429 and budget is None else 3)
            continue
        failed = 0  # przerywamy dopiero po trzech błędach z rzędu
        asked += len(part)
        for i in part:
            ids = found.get(i) or set()
            # kilka różnych numerów = niepewne dopasowanie, zostaje wyszukiwarka
            one = next(iter(ids)) if len(ids) == 1 else None
            cache[i] = {"fw": one if one and one.isdigit() else None, "d": today.isoformat()}
    # numery sprawdzone w Filmwebie i uznane za błędne (prowadziły do innego tytułu)
    try:
        with open(REJECTED, encoding="utf-8") as f:
            rejected = json.load(f)
    except (OSError, ValueError):
        rejected = {}
    added = 0
    for r in missing:
        hit = cache.get(r["imdb"], {}).get("fw")
        if hit and hit not in rejected.get(r["imdb"], []):
            r["fw"] = hit
            added += 1
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, separators=(",", ":"))
    except OSError as e:
        print("Filmweb: nie zapisano pamięci podręcznej:", e)
    print("Filmweb: dopisano numerów:", added, "| sprawdzono w Wikidata:", asked, "z", len(ask))
    return added


if __name__ == "__main__":
    db = catalog.read_db()
    with open(catalog.INDEX, encoding="utf-8", newline="") as f:
        html = f.read()
    if fill(db, budget=None):
        html = catalog.write_db(db, html)
        with open(catalog.INDEX, "w", encoding="utf-8", newline="") as f:
            f.write(html)
        print("zapisano index.html i data.json")
