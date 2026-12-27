"""Scala pobrany katalog JustWatch (scripts/fetch_catalog.mjs) z bazą w data.json (i blokiem startowym w index.html).

Dopasowanie: IMDb -> tytuł+rok+typ -> tytuł+rok±1. Zachowuje pola, których
JustWatch nie zna (ot, fw, a). Ustawia datę „Stan bazy” w nagłówku.
Kończy się błędem (kod 1) i niczego nie zapisuje, gdy wynik wygląda podejrzanie.
"""
import json, re, unicodedata, collections, datetime, os, sys
import catalog, fill_fw, people

TODAY_D = datetime.date.today()
TODAY = TODAY_D.isoformat()
YEAR_MAX = TODAY_D.year

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(ROOT, ".cache")
INDEX = os.path.join(ROOT, "index.html")
PK = {"nfx": "Netflix", "prv": "Prime Video", "dnp": "Disney+", "mxx": "HBO Max", "cpr": "Canal+", "sst": "SkyShowtime"}
MONTHS = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
          "sierpnia", "września", "października", "listopada", "grudnia"]

def norm(s):
    s = unicodedata.normalize("NFD", s.lower().replace("ł", "l"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

def clean(t):
    """Porządkuje tytuł ze źródła: spacje, doklejony rok „(2018)” i numer odcinka „S01E01”."""
    # tylko zwykłe spacje: twarde (\xa0) po „w”, „i”, „z” to celowa polska typografia źródła
    t = re.sub(r" {2,}", " ", t).strip(" ")
    t = re.sub(r"\s*\((?:19|20)\d{2}\)$", "", t)
    t = re.sub(r"\s+S\d{1,2}\s?E\d{1,3}$", "", t)
    return t

def placeholder(t):
    return bool(re.match(r"(?i)^untitled\b", t.strip()))

html = open(INDEX, encoding="utf-8").read()
db = catalog.read_db()
# kody, które trafiły do bazy zamiast polskich nazw krajów
KODY = {"BY": "Białoruś", "BN": "Brunei", "ZM": "Zambia", "NE": "Niger", "FJ": "Fidżi"}
for r in db:
    if r.get("c"):
        r["c"] = " / ".join(KODY.get(k, k) for k in r["c"].split(" / "))
cat = json.load(open(os.path.join(DATA_DIR, "catalog.json"), encoding="utf-8"))
# tytuły z rankingów, których pobranie katalogu nie zwróciło (top_dodatkowe.json, ważne 14 dni)
from rank_match import match_title, load_aliases
_ex = os.path.join(ROOT, "top_dodatkowe.json")
if os.path.exists(_ex):
    _by_id = {e["node"]["id"]: e for e in cat}
    _n = 0
    for e in json.load(open(_ex, encoding="utf-8")):
        if (TODAY_D - datetime.date.fromisoformat(e["data"])).days > 14:
            continue
        if e["node"]["id"] in _by_id:
            for k in e["pkgs"]:
                if k not in _by_id[e["node"]["id"]]["pkgs"]:
                    _by_id[e["node"]["id"]]["pkgs"].append(k); _n += 1
        else:
            cat.append({"node": e["node"], "pkgs": list(e["pkgs"])}); _by_id[e["node"]["id"]] = cat[-1]; _n += 1
    print("tytuły dodatkowe z rankingów:", _n)
CAT_IMDB = {(e["node"]["content"].get("externalIds") or {}).get("imdbId") for e in cat} - {None}
top_path = os.path.join(DATA_DIR, "toplist.json")
TOP = json.load(open(top_path, encoding="utf-8")) if os.path.exists(top_path) else {}
# TOP każdej platformy: {"nfx": {id_justwatch: miejsce}, ...} -> pole kp {"n": miejsce, ...}
topp_path = os.path.join(DATA_DIR, "toplist_pkg.json")
TOPP = json.load(open(topp_path, encoding="utf-8")) if os.path.exists(topp_path) else {}
def kp(node_id):
    out = {LPRE[pkg][0]: ranks[node_id] for pkg, ranks in TOPP.items() if pkg in LPRE and node_id in ranks}
    return out or None

by_imdb = collections.defaultdict(list)
by_key = collections.defaultdict(list)
for i, r in enumerate(db):
    if r.get("imdb"):
        by_imdb[r["imdb"]].append(i)
    by_key[(norm(clean(r["t"])), r.get("y"), r["typ"])].append(i)

used = set()
def find(n):
    c = n["content"]
    typ = "film" if n["objectType"] == "MOVIE" else "serial"
    imdb = (c.get("externalIds") or {}).get("imdbId"); y = c.get("originalReleaseYear"); t = clean(c["title"])
    if imdb:
        for i in by_imdb.get(imdb, []):
            if i not in used and db[i]["typ"] == typ:
                return i
    # po tytule nie przejmuj wiersza, którego IMDb należy do innego tytułu z katalogu
    # (np. dwa różne seriale „Lazarus” 2025 nie mogą zamienić się danymi)
    def ok(i):
        ri = db[i].get("imdb")
        return i not in used and not (ri and ri != imdb and ri in CAT_IMDB)
    for i in by_key.get((norm(t), y, typ), []):
        if ok(i):
            return i
    if y:
        for dy in (1, -1):
            for i in by_key.get((norm(t), y + dy, typ), []):
                if ok(i):
                    return i
    return None

# linki do tytułów na platformach (skrócone do identyfikatora/ścieżki)
LPRE = {
    "nfx": ("n", "https://www.netflix.com/title/"),
    "prv": ("p", "https://app.primevideo.com/detail?gti=amzn1.dv.gti."),
    "dnp": ("d", "https://www.disneyplus.com/browse/entity-"),
    "mxx": ("h", "https://play.hbomax.com/"),
    "cpr": ("c", "https://www.canalplus.com/pl/"),
    "sst": ("s", "https://www.skyshowtime.com/pl/stream/"),
}
def links(n, pkgs):
    out = {}
    for o in n.get("offers") or []:
        sn = (o.get("package") or {}).get("shortName")
        url = o.get("standardWebURL")
        if sn not in LPRE or sn not in pkgs or not url: continue
        k, pre = LPRE[sn]
        if k in out: continue
        url = url.replace("?utm_source=universal_search", "").replace("&utm_source=universal_search", "")
        out[k] = url[len(pre):] if url.startswith(pre) else url
    return out

# mapa krajów (kod -> nazwa) uczona z istniejących danych
CC = {"US": "USA", "GB": "Wielka Brytania", "ZA": "RPA", "MA": "Maroko"}
learn = collections.defaultdict(collections.Counter)
matches = {}
for e in cat:
    i = find(e["node"])
    if i is not None:
        used.add(i); matches[e["node"]["id"]] = i
        codes = e["node"]["content"].get("productionCountries") or []
        c = db[i].get("c")
        if len(codes) == 1 and c and " / " not in c:
            learn[codes[0]][c] += 1
CC.update({k: v.most_common(1)[0][0] for k, v in learn.items()})
CC.update(KODY)

def country(codes):
    if not codes: return None
    out = []
    for k in codes:
        if k not in CC:
            print("NIEZNANY KOD KRAJU:", k); return None
        out.append(CC[k])
    return " / ".join(out)

new_db, added, plat, rat = [], [], [], 0
credits = []  # obsada wierszy new_db, w tej samej kolejności
for e in cat:
    n = e["node"]; c = n["content"]
    if placeholder(c["title"]): continue
    typ = "film" if n["objectType"] == "MOVIE" else "serial"
    p = sorted(PK[k] for k in e["pkgs"])
    score = (c.get("scoring") or {}).get("imdbScore")
    votes = (c.get("scoring") or {}).get("imdbVotes")
    imdb = (c.get("externalIds") or {}).get("imdbId")
    ot = (c.get("originalTitle") or "").strip()
    i = matches.get(n["id"])
    if i is not None:
        r = dict(db[i])
        r["t"] = clean(r["t"])
        r.pop("k", None); r.pop("kp", None)
        if n["id"] in TOP: r["k"] = TOP[n["id"]]
        if kp(n["id"]): r["kp"] = kp(n["id"])
        if r["p"] != p:
            plat.append((r["t"], r.get("y"), r["p"], p))
        r["p"] = p
        if score is not None and score != r.get("r"):
            rat += 1; r["r"] = score
        if votes: r["v"] = int(votes)
        elif "v" in r: del r["v"]
        lk = links(n, e["pkgs"])
        if lk: r["u"] = lk
        elif "u" in r: del r["u"]
        if imdb and not r.get("imdb"):
            r["imdb"] = imdb
        if ot and "ot" not in r and norm(ot) != norm(r["t"]):
            nr = {}
            for k, v in r.items():
                nr[k] = v
                if k == "t": nr["ot"] = ot
            r = nr
        new_db.append(r); credits.append(c.get("credits"))
    else:
        y = c.get("originalReleaseYear")
        if not y or y < 1940 or y > YEAR_MAX:
            continue
        row = {"t": clean(c["title"])}
        if ot and norm(ot) != norm(clean(c["title"])):
            row["ot"] = ot
        row["y"] = y
        if score is not None: row["r"] = score
        row["p"] = p
        row["d"] = f"{(y//10)*10}-{(y//10)*10+9}"
        cn = country(c.get("productionCountries") or [])
        if cn: row["c"] = cn
        if imdb: row["imdb"] = imdb
        row["typ"] = typ
        gs = [g["translation"] for g in (c.get("genres") or []) if g.get("translation")]
        if gs: row["g"] = gs
        if c.get("runtime"): row["rt"] = c["runtime"]
        if votes: row["v"] = int(votes)
        lk = links(n, e["pkgs"])
        if lk: row["u"] = lk
        row["a"] = TODAY
        if n["id"] in TOP: row["k"] = TOP[n["id"]]
        if kp(n["id"]): row["kp"] = kp(n["id"])
        new_db.append(row); added.append(row); credits.append(c.get("credits"))

removed = [db[i] for i in range(len(db)) if i not in used]

for r in new_db:
    assert r["p"] and all(p in PK.values() for p in r["p"]), r
    assert r["typ"] in ("film", "serial") and 1940 <= r["y"] <= YEAR_MAX, r
    assert r["d"] == f"{(r['y']//10)*10}-{(r['y']//10)*10+9}", r

GFIX = {"Mystery & Thriller": "Thriller", "Science-Fiction": "Sci-Fi"}
gfixed = 0
for r in new_db:
    if any(g in GFIX for g in r.get("g", [])):
        ng = []
        for g in r["g"]:
            g = GFIX.get(g, g)
            if g not in ng: ng.append(g)
        r["g"] = ng; gfixed += 1

# ręczny TOP 10 platform (top_reczny.json) nadpisuje JustWatch, gdy jest świeży (<= 8 dni)
TOPSRC = {}
mp = os.path.join(ROOT, "top_reczny.json")
if os.path.exists(mp):
    man = json.load(open(mp, encoding="utf-8"))
    for L, spec in man.items():
        if L.startswith("_") or not isinstance(spec, dict): continue
        for typ in ("film", "serial"):
            # data i źródło mogą być wspólne dla platformy albo osobne dla filmów i seriali
            dstr = spec.get("data_" + typ, spec.get("data"))
            zrodlo = spec.get("zrodlo_" + typ, spec.get("zrodlo", "app"))
            try:
                age = (TODAY_D - datetime.date.fromisoformat(dstr)).days
            except Exception:
                continue
            titles = spec.get(typ) or []
            if not titles or age > 8: continue
            names = {"n": "Netflix", "p": "Prime Video", "d": "Disney+", "h": "HBO Max", "c": "Canal+", "s": "SkyShowtime"}
            pn = names[L]
            pool = [r for r in new_db if r["typ"] == typ and pn in r["p"]]
            found = {}
            aliases = load_aliases()
            for rank, t in enumerate(titles, 1):
                hit, how = match_title(t, pool, aliases)
                if hit: found[rank] = hit
                else: print("UWAGA ręczny TOP: brak w bazie:", pn, typ, rank, t)
            if len(found) < 5:
                print("UWAGA ręczny TOP pominięty (za mało dopasowań):", pn, typ); continue
            for r in pool:
                if "kp" in r and L in r["kp"]:
                    del r["kp"][L]
                    if not r["kp"]: del r["kp"]
            for rank, r in found.items():
                r.setdefault("kp", {})[L] = rank
            TOPSRC.setdefault(L, {})[typ] = {"d": dstr, "z": zrodlo}
            print("ręczny TOP", pn, typ, "dopasowano", len(found), "z", len(titles))

# oficjalny TOP 10 platform z API (scripts/fetch_top_api.py): gdy świeży (<= 2 dni) i nowszy niż ręczny, ma pierwszeństwo
ap = os.path.join(DATA_DIR, "top_api.json")
if os.path.exists(ap):
    api = json.load(open(ap, encoding="utf-8"))
    try:
        api_age = (TODAY_D - datetime.date.fromisoformat(api["date"])).days
    except Exception:
        api_age = 99
    names = {"n": "Netflix", "p": "Prime Video", "d": "Disney+", "h": "HBO Max", "c": "Canal+", "s": "SkyShowtime"}
    for L in "npdhc":
        for typ in ("film", "serial"):
            items = (api.get(L) or {}).get(typ) or []
            if len(items) < 5 or api_age > 2: continue
            # ręczna lista z tego samego dnia lub nowsza wygrywa: API bywa niepełne (brakuje pozycji z FlixPatrol)
            man_top = TOPSRC.get(L, {}).get(typ)
            if man_top and man_top["d"] >= api["date"]: continue
            pn = names[L]
            pool = [r for r in new_db if r["typ"] == typ and pn in r["p"]]
            by_im = {}
            for r in sorted(pool, key=lambda r: r["y"]):
                if r.get("imdb"): by_im[r["imdb"]] = r
            found = {}
            for rank, it in enumerate(items, 1):
                r = by_im.get(it.get("imdb"))
                if r is None:
                    for t in (it.get("t"), it.get("ot")):
                        if t:
                            r, _ = match_title(t, pool, load_aliases())
                            if r: break
                if r is not None: found[rank] = r
                else: print("UWAGA TOP z API: brak w bazie:", pn, typ, rank, it.get("t"))
            if len(found) < 5:
                print("UWAGA TOP z API pominięty (za mało dopasowań):", pn, typ, len(found), "z", len(items)); continue
            for r in pool:
                if "kp" in r and L in r["kp"]:
                    del r["kp"][L]
                    if not r["kp"]: del r["kp"]
            for rank, r in found.items():
                r.setdefault("kp", {})[L] = rank
            TOPSRC.setdefault(L, {})[typ] = {"d": api["date"], "z": "api"}
            # API pomija tytuły spoza swojego katalogu — strona mówi wtedy, ilu brakuje
            if len(items) < 10: TOPSRC[L][typ]["u"] = 10 - len(items)
            print("TOP z API", pn, typ, "dopasowano", len(found), "z", len(items))

print("było:", len(db), "-> jest:", len(new_db))
print("nowe:", len(added), [(r["t"], r["y"], r["p"]) for r in added])
print("usunięte:", len(removed), [(r["t"], r.get("y"), r["p"]) for r in removed])
print("zmiany platform:", len(plat))
for x in plat[:20]: print("   ", x)
print("zmiany ocen:", rat)
print("ujednolicone gatunki:", gfixed)
print("TOP 10:", sorted(((r["typ"], r["k"], r["t"]) for r in new_db if "k" in r)))
for L in "npdhcs":
    print("TOP", L, sorted(((r["typ"], r["kp"][L], r["t"]) for r in new_db if L in r.get("kp", {}))))

# bezpieczniki: nie publikuj, gdy pobranie wyraźnie się nie udało
counts = collections.Counter(p for r in new_db for p in r["p"])
old_counts = collections.Counter(p for r in db for p in r["p"])
problems = []
if len(new_db) < 0.9 * len(db):
    problems.append(f"za mało tytułów: {len(new_db)} wobec {len(db)}")
for p, old in old_counts.items():
    if counts.get(p, 0) < 0.8 * old:
        problems.append(f"{p}: {counts.get(p, 0)} wobec {old}")
if len(removed) > 1500:
    problems.append(f"za dużo usuniętych: {len(removed)}")
if problems:
    print("PRZERWANO, baza nie została zapisana:", "; ".join(problems))
    sys.exit(1)

fill_fw.fill(new_db)  # numery Filmwebu dla bezpośrednich linków; błąd sieci niczego nie przerywa
html = catalog.write_db(new_db, html)
people.write(zip(new_db, credits))  # reżyserzy i obsada dla wyszukiwarki
html = re.sub(r'(<script type="application/json" id="topsrc">).*?(</script>)', lambda mm: mm.group(1) + json.dumps(TOPSRC, ensure_ascii=False, separators=(",", ":")) + mm.group(2), html, count=1, flags=re.S)
stan = f"Stan bazy: {TODAY_D.day} {MONTHS[TODAY_D.month - 1]} {TODAY_D.year}"
html, nk = re.subn(r"Stan bazy: \d{1,2} \S+ \d{4}", stan, html)
print(stan, "(podmieniono:", nk, ")")
open(INDEX, "w", encoding="utf-8", newline="").write(html)
print("zapisano index.html i data.json")

# data ostatniej zmiany w mapie strony dla Google
sm = os.path.join(ROOT, "sitemap.xml")
if os.path.exists(sm):
    x = open(sm, encoding="utf-8").read()
    x = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{TODAY}</lastmod>", x)
    open(sm, "w", encoding="utf-8", newline="").write(x)
    print("sitemap.xml: lastmod", TODAY)
