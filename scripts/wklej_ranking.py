"""Wklejanie rankingów TOP 10 platform (FlixPatrol, aplikacje) do bazy GdzieObejrzę.

Użycie (z folderu repozytorium):
    python scripts/wklej_ranking.py                 # tekst ze schowka (Ctrl+A, Ctrl+C na stronie FlixPatrol)
    python scripts/wklej_ranking.py plik.md         # tekst z pliku (także tabele markdown jak w top10_streaming_*.md)
    python scripts/wklej_ranking.py --platforma n --typ film --zrodlo app     # lista z aplikacji, jeden tytuł w wierszu
Opcje: --data RRRR-MM-DD (domyślnie dziś), --tylko h,p,s (wybrane platformy), --bez-wyslania (nie pytaj o commit/push).

Co robi: wyciąga listy TOP 10 -> zapisuje do top_reczny.json -> dopasowuje tytuły do bazy (aliasy, IMDb) ->
brakujące (np. angielskie nazwy z FlixPatrol) wyszukuje w JustWatch, zapisuje alias w top_aliasy.json albo,
gdy tytułu nie ma w bazie, dopisuje go do top_dodatkowe.json (dołączy przy najbliższej aktualizacji bazy).
Na końcu pyta, czy zrobić commit i push (blokują one automatyczną aktualizację, jeśli zostaną niezapisane).
"""
import argparse, datetime, difflib, json, os, re, subprocess, sys, urllib.request

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rank_match import norm, loose, match_title, load_aliases, ROOT, ALIAS_PATH

INDEX = os.path.join(ROOT, "index.html")
MANUAL = os.path.join(ROOT, "top_reczny.json")
EXTRA = os.path.join(ROOT, "top_dodatkowe.json")
PN = {"n": "Netflix", "p": "Prime Video", "d": "Disney+", "h": "HBO Max", "c": "Canal+", "s": "SkyShowtime"}
JW = {"n": "nfx", "p": "prv", "d": "dnp", "h": "mxx", "c": "cpr", "s": "sst"}
JW_ALL = set(JW.values())

# nazwy usług w tekście -> litera platformy (None = usługa, której nie śledzimy)
SERVICES = {
    "netflix": "n", "hbo max": "h", "max": "h", "prime video": "p", "amazon prime video": "p", "amazon prime": "p",
    "skyshowtime": "s", "sky showtime": "s", "canal+": "c", "canal plus": "c", "canal+ online": "c",
    "disney+": "d", "disney plus": "d", "disney": "d", "apple tv+": None, "apple tv": None, "rakuten tv": None, "player": None,
    "tvp vod": None, "cda premium": None, "viaplay": None, "paramount+": None, "hulu": None, "polsat box go": None,
    "polsat box": None, "ipla": None, "megogo": None, "filmbox": None, "mubi": None, "amazon": None,
}


def clean_title(s):
    s = re.sub(r"\s*[\u25b2\u25bc\u2191\u2193\u2192\u2013\u2014\-]\s*\d*\s*$", "", s.strip())  # strzałki zmiany miejsca
    s = re.sub(r"\s+\d+\s*(days?|dni|dzień)\b.*$", "", s, flags=re.I)  # „12 days” w FlixPatrol
    return s.strip(" \t|*_`")


def parse_text(text):
    """Zwraca {litera: {"film": [...], "serial": [...]}} z tekstu strony/tabeli markdown."""
    out, plat, typ, table = {}, None, None, None
    lines = [l.rstrip() for l in text.replace("\r", "").split("\n")]

    def put(p, t, title):
        title = clean_title(title)
        if not p or not t or not title:
            return
        lst = out.setdefault(p, {"film": [], "serial": []})[t]
        if len(lst) < 10 and title not in lst:
            lst.append(title)

    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        i += 1
        if not s:
            continue
        head = re.sub(r"^[#*\s]+|[*\s:]+$", "", s).lower()
        if head in SERVICES:                                  # nagłówek usługi
            plat, typ, table = SERVICES[head], None, None
            continue
        if re.match(r"^\|\s*#?\s*\|", s) and re.search(r"film|movie", s, re.I):   # nagłówek tabeli md
            cells = [c.strip().lower() for c in s.strip("|").split("|")]
            table = [("film" if re.search(r"film|movie", c) else "serial" if re.search(r"serial|series|show", c) else None) for c in cells]
            continue
        if table is not None and s.startswith("|"):
            if re.match(r"^\|[\s:\-|]+\|?$", s):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            for ci, c in enumerate(cells):
                if ci < len(table) and table[ci] and not re.fullmatch(r"\d+", c):
                    put(plat, table[ci], c)
            continue
        low = s.lower()
        if len(s) < 40 and re.search(r"\b(movies?|filmy?)\b", low) and not re.match(r"^\d", s):
            typ, table = "film", None
            continue
        if len(s) < 40 and re.search(r"\b(tv shows?|series|seriale?)\b", low) and not re.match(r"^\d", s):
            typ, table = "serial", None
            continue
        m = re.match(r"^(\d{1,2})\s*[.)]?\s+(.+)$", s)
        if m and plat is not None and typ:
            put(plat, typ, m.group(2))
            continue
        if re.fullmatch(r"\d{1,2}\.?", s) and plat is not None and typ:   # numer w osobnym wierszu, tytuł niżej
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i < len(lines):
                put(plat, typ, lines[i])
                i += 1
    return out


def parse_plain(text):
    res = []
    for l in text.replace("\r", "").split("\n"):
        l = re.sub(r"^\s*\d{1,2}\s*[.)]?\s+", "", l).strip()
        if l:
            res.append(clean_title(l))
    return res[:10]


# ---------- JustWatch ----------
API = "https://apis.justwatch.com/graphql"
QS = """query Q($country: Country!, $language: Language!, $filter: TitleFilter) {
  popularTitles(country: $country, first: 8, filter: $filter, sortBy: POPULAR) {
    edges { node {
      id objectType objectId
      content(country: $country, language: $language) {
        title originalTitle originalReleaseYear runtime
        genres { shortName translation(language: $language) }
        externalIds { imdbId }
        scoring { imdbScore imdbVotes }
        productionCountries
      }
      offers(country: $country, platform: WEB, filter: { monetizationTypes: [FLATRATE] }) {
        standardWebURL package { shortName }
      }
    } }
  } }"""


def jw_search(title, typ):
    body = json.dumps({"query": QS, "variables": {"country": "PL", "language": "pl", "filter": {
        "searchQuery": title, "objectTypes": ["MOVIE" if typ == "film" else "SHOW"]}}}).encode()
    req = urllib.request.Request(API, body, {"content-type": "application/json",
                                             "user-agent": "Mozilla/5.0 (GdzieObejrze ranking)"})
    j = json.load(urllib.request.urlopen(req, timeout=40))
    return [e["node"] for e in (j.get("data") or {}).get("popularTitles", {}).get("edges", [])]


def node_pkgs(n):
    return sorted({(o.get("package") or {}).get("shortName") for o in n.get("offers") or []} & JW_ALL)


def resolve(title, typ, letter):
    """Szuka tytułu w JustWatch; zwraca (węzeł, pewność) albo (None, None)."""
    try:
        nodes = jw_search(title, typ)
    except Exception as e:
        print("   JustWatch nie odpowiedział:", e)
        return None, None
    for pos, n in enumerate(nodes):
        if JW[letter] not in node_pkgs(n):
            continue
        c = n["content"]
        l = loose(title)
        sims = []
        for x in (c["title"], c.get("originalTitle")):
            lx = loose(x or "")
            sims.append(difflib.SequenceMatcher(None, l, lx).ratio())
            if len(l) >= 5 and re.search(r"(^| )" + re.escape(l) + r"( |$)", lx):   # np. „Guardiana de dragones (Dragonkeeper)”
                sims.append(0.9)
        sim = max(sims)
        if pos == 0 or sim >= 0.6:
            return n, ("pewne" if sim >= 0.6 else "do sprawdzenia")
    return None, None


# ---------- zapis ----------
def load_json(path, default):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default


def save_json(path, data):
    open(path, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def store(parsed, date, source):
    man = load_json(MANUAL, {})
    for L, d in parsed.items():
        spec = man.get(L, {})
        # stary format (jedna data na platformę) -> daty osobno dla filmów i seriali
        for t in ("film", "serial"):
            if "data" in spec:
                spec.setdefault("data_" + t, spec["data"])
                spec.setdefault("zrodlo_" + t, spec.get("zrodlo", "app"))
        spec.pop("data", None); spec.pop("zrodlo", None)
        for t in ("film", "serial"):
            if d.get(t):
                spec[t] = d[t]
                spec["data_" + t] = date
                spec["zrodlo_" + t] = source.get(L, "flixpatrol")
        man[L] = spec
    save_json(MANUAL, man)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plik", nargs="?")
    ap.add_argument("--platforma", choices=list(PN))
    ap.add_argument("--typ", choices=["film", "serial"])
    ap.add_argument("--zrodlo", choices=["app", "flixpatrol"])
    ap.add_argument("--data", default=datetime.date.today().isoformat())
    ap.add_argument("--bez-wyslania", action="store_true")
    ap.add_argument("--tak", action="store_true", help="przyjmij bez pytania także niepewne dopasowania JustWatch")
    ap.add_argument("--tylko", help="tylko wybrane platformy, np. h,p,s (litery: n p h c s)")
    a = ap.parse_args()

    if a.plik and a.plik != "-":
        text = open(a.plik, encoding="utf-8").read()
    elif a.plik == "-":
        text = sys.stdin.read()
    else:
        text = subprocess.run(["powershell", "-NoProfile", "-Command",
                               "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                              capture_output=True, encoding="utf-8").stdout
        if not text.strip():
            sys.exit("Schowek jest pusty. Skopiuj stronę (Ctrl+A, Ctrl+C) i uruchom ponownie.")
    source = {}
    if a.platforma:
        if not a.typ:
            sys.exit("Z --platforma podaj też --typ film|serial.")
        parsed = {a.platforma: {"film": [], "serial": []}}
        parsed[a.platforma][a.typ] = parse_plain(text)
        source[a.platforma] = a.zrodlo or "app"
    else:
        parsed = parse_text(text)
        for L in parsed:
            source[L] = a.zrodlo or "flixpatrol"
    only = set(a.tylko.split(",")) if a.tylko else set(PN)
    parsed = {L: d for L, d in parsed.items() if (d["film"] or d["serial"]) and L in only}
    if not parsed:
        sys.exit("Nie rozpoznałem żadnego rankingu w tekście. Sprawdź format albo użyj --platforma/--typ.")

    html = open(INDEX, encoding="utf-8").read()
    db = json.loads(re.search(r'id="data">(.*?)</script>', html, re.S).group(1).replace("<\\/", "</"))
    aliases = load_aliases()
    alias_file = load_json(ALIAS_PATH, {"_opis": "Nazwa z rankingu -> tytuł w bazie albo numer IMDb (tt…). Uzupełniane automatycznie przez wklej_ranking.py; można poprawiać ręcznie."})
    extras = load_json(EXTRA, [])
    extra_ids = {e["node"]["id"] for e in extras}
    today = datetime.date.today().isoformat()
    report, todo_sprawdz = [], []

    store(parsed, a.data, source)
    print("Zapisano do top_reczny.json (stan na %s):" % a.data)
    for L, d in parsed.items():
        print("  %-12s filmy: %2d  seriale: %2d  [%s]" % (PN[L], len(d["film"]), len(d["serial"]), source[L]))
        for t in ("film", "serial"):
            if d[t] and len(d[t]) < 10:
                print("    UWAGA: %s %s — tylko %d pozycji (oczekiwano 10)" % (PN[L], t, len(d[t])))

    print("\nDopasowanie do bazy:")
    for L, d in parsed.items():
        for t in ("film", "serial"):
            titles = d[t]
            if not titles:
                continue
            pool = [r for r in db if r["typ"] == t and PN[L] in r["p"]]
            ok = 0
            lines = []
            for rank, title in enumerate(titles, 1):
                r, how = match_title(title, pool, aliases)
                if r:
                    ok += 1
                    if how != "dokładny":
                        lines.append("   %2d. %-45s -> %s (%s)" % (rank, title, r["t"], how))
                    continue
                n, conf = resolve(title, t, L)
                if not n:
                    lines.append("   %2d. %-45s BRAK (nie znaleziono w JustWatch w abonamencie %s)" % (rank, title, PN[L]))
                    continue
                c = n["content"]
                imdb = (c.get("externalIds") or {}).get("imdbId")
                if conf != "pewne":
                    q = "   ? %s %s %d. „%s” = „%s” (%s, IMDb %s)? [t/N] " % (PN[L], t, rank, title, c["title"], c.get("originalReleaseYear"), imdb)
                    try:
                        yes = a.tak or input(q).strip().lower() in ("t", "tak", "y")
                    except EOFError:
                        yes = False
                    if not yes:
                        lines.append("   %2d. %-45s POMINIĘTO (odrzucone dopasowanie „%s”)" % (rank, title, c["title"]))
                        continue
                # alias po numerze IMDb; gdy go brak — po polskim tytule z JustWatch
                alias_file[title] = imdb or c["title"]
                aliases[norm(title)] = imdb or c["title"]
                inbase = [x for x in pool if imdb and x.get("imdb") == imdb]
                if inbase:
                    ok += 1
                    lines.append("   %2d. %-45s -> %s [JustWatch, alias zapisany]" % (rank, title, c["title"]))
                else:
                    if n["id"] not in extra_ids:
                        extras.append({"node": n, "pkgs": node_pkgs(n), "data": today})
                        extra_ids.add(n["id"])
                    lines.append("   %2d. %-45s -> %s (%s) [nie ma w bazie — dołączy przy aktualizacji]" % (rank, title, c["title"], c.get("originalReleaseYear")))
            head = "%s — %s: w bazie %d/%d" % (PN[L], "filmy" if t == "film" else "seriale", ok, len(titles))
            print(head)
            for l in lines:
                print(l)

    save_json(ALIAS_PATH, alias_file)
    # wygasłe wpisy dodatkowe (starsze niż 14 dni) usuwamy przy okazji
    keep = [e for e in extras if (datetime.date.today() - datetime.date.fromisoformat(e["data"])).days <= 14]
    save_json(EXTRA, keep)
    print("\nPozycje oznaczone „dołączy przy aktualizacji” trafią do bazy po najbliższym uruchomieniu update_local.ps1 (7:00/12:00/18:00).")

    if a.bez_wyslania:
        return
    ans = input("\nZrobić commit i push (top_reczny.json, top_aliasy.json, top_dodatkowe.json)? [T/n] ").strip().lower()
    if ans in ("", "t", "tak", "y"):
        files = ["top_reczny.json", "top_aliasy.json", "top_dodatkowe.json"]
        subprocess.run(["git", "add", "--"] + files, cwd=ROOT, check=True)
        msg = "Rankingi TOP 10 z %s (%s)" % ("aplikacji/FlixPatrol", a.data)
        r = subprocess.run(["git", "commit", "-q", "-m", msg + "\n\nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"], cwd=ROOT)
        if r.returncode == 0:
            subprocess.run(["git", "push", "-q", "origin", "main"], cwd=ROOT, check=True)
            print("Wysłano. Ranking pojawi się po najbliższej aktualizacji bazy (lub uruchom scripts\\update_local.ps1).")
        else:
            print("Nic do zapisania (bez zmian).")
    else:
        print("Zostawiono lokalnie. Pamiętaj: niezapisane zmiany blokują automatyczną aktualizację bazy.")


if __name__ == "__main__":
    main()
