"""Strony „gdzie obejrzeć [tytuł]”: /gdzie-obejrzec/<tytul>-<rok>/ i ich lista /gdzie-obejrzec/.

Wywoływane z gen_pages.py (build). Rejestr scripts/title_pages.json pamięta:
  pages   – utworzone strony i ostatnie dane o tytule (strona nie znika, gdy tytuł
            wypadnie z rankingu albo z abonamentu),
  meta    – premierę, sezony, reżyserię i obsadę pobrane z JustWatch,
  top_log – od kiedy, ile dni i jak wysoko tytuł był w rankingach TOP 10.
Nowe strony dostają tytuły z bieżących TOP 10: najpierw polskie, potem
najświeższe premiery, łącznie do LIMIT. Cudzych opisów i plakatów nie bierzemy.
"""
import datetime, hashlib, json, os, re, subprocess, unicodedata, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(ROOT, ".cache")
REGISTRY = os.path.join(ROOT, "scripts", "title_pages.json")
BASE = "gdzie-obejrzec"
LIMIT = 150
MIN_YEAR = 2015   # nowe strony bez wieloletnich serii (np. „Na Wspólnej” od 2003)
HISTORY_START = "2026-12-09"   # pierwszy dzień rankingów platform w repo
LETTERS = "npdhcs"
KIND = {"film": ("Film", "film", "filmów", "filmie"), "serial": ("Serial", "serial", "seriali", "serialu")}


# ---------- pomocnicze ----------
def norm(s):
    s = s.lower().replace("ł", "l")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def tkey(r):
    return f'{r["typ"]}|{norm(r["t"])}|{r.get("y")}'


def slugify(s):
    return norm(s).replace(" ", "-")


def is_polish(r):
    return "Polska" in (r.get("c") or "")


def top_now(db):
    """Bieżące rankingi w tej samej kolejności co na stronach: (kod, typ, miejsce, wiersz)."""
    out = []
    for typ in ("film", "serial"):
        rows = sorted([r for r in db if r["typ"] == typ and r.get("k")], key=lambda r: r["k"])[:10]
        out += [("pl", typ, r["k"], r) for r in rows]
        for L in LETTERS:
            rows = sorted([r for r in db if r["typ"] == typ and (r.get("kp") or {}).get(L)], key=lambda r: r["kp"][L])[:10]
            out += [(L, typ, r["kp"][L], r) for r in rows]
    return out


def log_top(log, db, day):
    for code, typ, rank, r in top_now(db):
        h = log.setdefault(tkey(r), {}).setdefault(code, {"first": day, "last": day, "days": 1, "best": rank})
        if day > h["last"]:
            h["last"] = day
            h["days"] += 1
        h["best"] = min(h["best"], rank)


def backfill(log):
    """Jednorazowo odtwarza historię rankingów z commitów (data.json, wcześniej blok w index.html)."""
    def git(*a):
        return subprocess.check_output(["git", "-C", ROOT, *a], stderr=subprocess.DEVNULL).decode("utf-8")
    revs = git("log", "--reverse", "--format=%H %cd", "--date=format:%Y-%m-%d", f"--since={HISTORY_START} 00:00").split("\n")
    for line in filter(None, revs):
        h, day = line.split()
        try:
            db = json.loads(git("show", f"{h}:data.json"))
        except subprocess.CalledProcessError:
            m = re.search(r'id="data">(.*?)</script>', git("show", f"{h}:index.html"), re.S)
            if not m:
                continue
            db = json.loads(m.group(1).replace("<\\/", "</"))
        log_top(log, db, day)


# ---------- szczegóły z JustWatch ----------
def node_ids(rows):
    path = os.path.join(DATA_DIR, "catalog.json")
    if not os.path.exists(path):
        return {}
    by_imdb, by_key = {}, {}
    for entry in json.load(open(path, encoding="utf-8")):
        n = entry["node"]
        c = n["content"]
        typ = "film" if n["objectType"] == "MOVIE" else "serial"
        imdb = (c.get("externalIds") or {}).get("imdbId")
        if imdb:
            by_imdb[(typ, imdb)] = n["id"]
        by_key[f'{typ}|{norm(c["title"])}|{c.get("originalReleaseYear")}'] = n["id"]
    out = {}
    for r in rows:
        nid = by_imdb.get((r["typ"], r.get("imdb"))) or by_key.get(tkey(r))
        if nid and re.fullmatch(r"t[ms]\d+", nid):
            out[tkey(r)] = nid
    return out


def fetch_meta(ids):
    fields = 'content(country:PL, language:"pl"){ originalReleaseDate ageCertification credits{ role name } }'
    out, items = {}, list(ids.items())
    for start in range(0, len(items), 25):
        chunk = items[start:start + 25]
        query = "query {" + " ".join(
            f'a{i}: node(id:"{nid}"){{ ... on Movie {{ {fields} }} ... on Show {{ totalSeasonCount {fields} }} }}'
            for i, (_, nid) in enumerate(chunk)) + "}"
        req = urllib.request.Request(
            "https://apis.justwatch.com/graphql", data=json.dumps({"query": query}).encode("utf-8"),
            headers={"content-type": "application/json", "user-agent": "Mozilla/5.0 (GdzieObejrze catalog update)"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp).get("data") or {}
        for i, (key, _) in enumerate(chunk):
            node = data.get(f"a{i}")
            if not node:
                continue
            c = node.get("content") or {}
            people = c.get("credits") or []
            out[key] = {
                "premiere": c.get("originalReleaseDate"),
                "age": c.get("ageCertification") or None,
                "seasons": node.get("totalSeasonCount"),
                "directors": [p["name"] for p in people if p["role"] == "DIRECTOR"][:3],
                "cast": [p["name"] for p in people if p["role"] == "ACTOR"][:6],
            }
    return out


# ---------- budowa stron ----------
def own_key(r):
    """Klucz wiersza bazy w mapie własnych stron (taki sam składa JavaScript w index.html)."""
    return f'{r["typ"]}|{r["y"]}|{r["t"]}|{r.get("imdb") or ""}'


def prepare(gp):
    """Rejestr, historia i wybór tytułów. Zwraca stan dla build(); state["own"] to mapa
    klucz wiersza -> adres własnej strony, potrzebna już przy budowie list TOP 10."""
    DB, today = gp.DB, gp.TODAY

    reg = json.load(open(REGISTRY, encoding="utf-8")) if os.path.exists(REGISTRY) else {}
    pages, metas, log = reg.setdefault("pages", {}), reg.setdefault("meta", {}), reg.setdefault("top_log", {})
    if not log:
        backfill(log)
    log_top(log, DB, today)

    by_imdb = {(r["typ"], r["imdb"]): r for r in DB if r.get("imdb")}
    by_key = {tkey(r): r for r in DB}

    def current(snap):
        return by_imdb.get((snap["typ"], snap.get("imdb"))) or by_key.get(tkey(snap))

    now = {}
    for code, typ, rank, r in top_now(DB):
        now.setdefault(tkey(r), {})[code] = rank

    # szczegóły: kandydaci z TOP 10 i już istniejące strony, których jeszcze nie znamy
    known_rows = [current(p["row"]) or p["row"] for p in pages.values()]
    cands = {tkey(r): r for _, _, _, r in top_now(DB)}
    missing = [r for k, r in {**cands, **{tkey(r): r for r in known_rows}}.items() if k not in metas]
    if missing:
        try:
            metas.update(fetch_meta(node_ids(missing)))
        except Exception as ex:            # brak sieci nie może zatrzymać generowania stron
            print("UWAGA: nie pobrano szczegółów tytułów z JustWatch:", ex)

    def premiere(r):
        return (metas.get(tkey(r)) or {}).get("premiere") or f'{r.get("y")}-00-00'

    # nowe strony
    have = {tkey(current(p["row"]) or p["row"]) for p in pages.values()}
    fresh = sorted([r for k, r in cands.items() if k not in have and k in metas and r["y"] >= MIN_YEAR],
                   key=premiere, reverse=True)
    for r in [r for r in fresh if is_polish(r)] + [r for r in fresh if not is_polish(r)]:
        if len(pages) >= LIMIT:
            break
        slug = f'{slugify(r["t"]) or r.get("imdb")}-{r["y"]}'
        if slug in pages:
            slug += "-" + r["typ"]
        pages[slug] = {"row": r, "since": today}

    rows_by_slug, gone = {}, set()
    for slug, p in pages.items():
        r = current(p["row"])
        if r:
            p["row"] = r
        else:
            gone.add(slug)
        rows_by_slug[slug] = p["row"]

    own = {own_key(r): f"/{BASE}/{slug}/" for slug, r in rows_by_slug.items() if slug not in gone}
    return {"reg": reg, "rows": rows_by_slug, "gone": gone, "own": own, "now": now, "premiere": premiere}


def build(gp, state):
    """gp = moduł gen_pages. Dodaje strony do gp.pages, zwraca {ścieżka: data ostatniej zmiany}."""
    e, DB, today = gp.e, gp.DB, gp.TODAY
    plat_name = {L: p for p, _, L in gp.PLATS}
    reg, rows_by_slug, gone = state["reg"], state["rows"], state["gone"]
    now, premiere = state["now"], state["premiere"]
    pages, metas, log = reg["pages"], reg["meta"], reg["top_log"]

    def day(d, year=False):
        x = datetime.date.fromisoformat(d)
        return f"{x.day} {gp.MONTHS_GEN[x.month - 1]}" + (f" {x.year}" if year else "")

    def join(names):
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " i " + names[-1]

    def sec(title, inner, note=""):
        note_html = f'<span class="sec-note">{e(note)}</span>' if note else ""
        return f'<section class="sec"><div class="sec-head"><h2>{e(title)}</h2>{note_html}</div>{inner}</section>'

    order = sorted(sorted(rows_by_slug), key=lambda s: premiere(rows_by_slug[s]), reverse=True)
    lastmod = {}
    for slug, p in pages.items():
        r, path = p["row"], f"/{BASE}/{slug}/"
        t, key, meta = r["t"], tkey(r), metas.get(tkey(r)) or {}
        Kind, kind, kind_gen, kind_loc = KIND[r["typ"]]
        plats = r["p"]

        # --- odpowiedź i przyciski
        fw_button = f'<a class="tag fw" href="{e(gp.fw_url(r))}" target="_blank" rel="noopener nofollow">Zobacz na Filmwebie ↗</a>'
        if slug in gone:
            intro = (f'{Kind} <strong>{e(t)}</strong> ({r["y"]}) nie jest teraz dostępny w&nbsp;abonamencie na żadnej z&nbsp;sześciu '
                     f'platform. Ostatnio był na {e(join(plats))}.')
            watch = f'<div class="watch">{fw_button}</div>'
        else:
            intro = (f'{Kind} <strong>{e(t)}</strong> ({r["y"]}) obejrzysz w&nbsp;Polsce w&nbsp;ramach abonamentu na '
                     f'<strong>{e(join(plats))}</strong>.')
            buttons = []
            for pl in plats:
                url = gp.plat_url(r, pl)
                buttons.append(f'<a class="tag tag-link" data-p="{e(pl)}" href="{e(url)}" target="_blank" rel="noopener nofollow">Oglądaj na {e(pl)} ↗</a>'
                               if url else f'<span class="tag" data-p="{e(pl)}">{e(pl)}</span>')
            watch = f'<div class="watch">{"".join(buttons)}{fw_button}</div>'

        # --- fakty
        facts = []
        if r.get("ot"): facts.append(("Tytuł oryginalny", r["ot"]))
        if meta.get("premiere"): facts.append(("Premiera", day(meta["premiere"], year=True)))
        if meta.get("seasons"):
            n = meta["seasons"]
            facts.append(("Sezony", f'{n} {gp.plural(n, "sezon", "sezony", "sezonów")}'))
        if r.get("g"): facts.append(("Gatunek", ", ".join(r["g"])))
        if r.get("rt"): facts.append(("Czas odcinka" if r["typ"] == "serial" else "Czas trwania", f'{r["rt"]} min'))
        if r.get("c"): facts.append(("Kraj produkcji", r["c"]))
        if meta.get("directors"): facts.append(("Reżyseria", ", ".join(meta["directors"])))
        if meta.get("cast"): facts.append(("Obsada", ", ".join(meta["cast"])))
        if meta.get("age"): facts.append(("Kategoria wiekowa", meta["age"]))
        if r.get("r"):
            v = r.get("v", 0)
            votes = f"{v // 1000} tys. głosów" if v >= 1000 else ""
            facts.append(("Ocena IMDb", f'{r["r"]:.1f}'.replace(".", ",") + "/10" + (f" ({votes})" if votes else "")))
        if r.get("a"): facts.append(("W naszym katalogu od", day(r["a"], year=True)))
        facts_html = '<dl class="facts">' + "".join(f"<dt>{e(a)}</dt><dd>{e(str(b))}</dd>" for a, b in facts) + "</dl>"

        body = watch + sec(f"O {kind_loc}", facts_html)

        # --- historia w rankingach
        lines = []
        for code in ["pl"] + list(LETTERS):
            h = (log.get(key) or {}).get(code)
            if not h:
                continue
            where = "w Polsce (popularność wg JustWatch)" if code == "pl" else f"na {plat_name[code]}"
            n = h["days"]
            when = day(h["first"]) if h["first"] == h["last"] else f'{day(h["first"])} – {day(h["last"])}'
            cur = now.get(key, {}).get(code)
            state = f" · teraz {cur}. miejsce" if cur else ""
            lines.append(f'<li><strong>TOP 10 {kind_gen} {e(where)}</strong><span>{when} · {n} {gp.plural(n, "dzień", "dni", "dni")}'
                         f' · najwyżej {h["best"]}. miejsce{state}</span></li>')
        if lines:
            body += sec("Miejsca w rankingach TOP 10", f'<ul class="hist">{"".join(lines)}</ul>',
                        f"nasze codzienne zapisy od {day(HISTORY_START, year=True)}")

        # --- inne strony tytułów z tej samej platformy
        main_plat = plats[0]
        others = [(f"/{BASE}/{s2}/", rows_by_slug[s2]["t"]) for s2 in order
                  if s2 != slug and s2 not in gone and main_plat in rows_by_slug[s2]["p"]][:8]
        if others:
            body += sec(f"Też popularne na {main_plat}", gp.chips(others))

        # --- podobne (wspólne gatunki, zbliżony rok)
        genres = set(r.get("g", []))
        similar = [x for x in DB if x["typ"] == r["typ"] and main_plat in x["p"] and tkey(x) != key
                   and x.get("r") and x.get("v", 0) >= gp.MIN_VOTES and genres & set(x.get("g", []))]
        similar.sort(key=lambda x: (-len(genres & set(x.get("g", []))), abs(x["y"] - r["y"]), -x["r"], x["t"]))
        if similar:
            body += gp.section(f"Podobne na {main_plat}", "wspólne gatunki, zbliżony rok", similar[:5], numbered=False, own=True)

        # --- dalej
        ps = gp.SLUG[main_plat]
        links = [(f"/{ps}/", f"{main_plat} – co obejrzeć"),
                 (f"/{ps}/{'seriale' if r['typ'] == 'serial' else 'filmy'}/", f"{'Seriale' if r['typ'] == 'serial' else 'Filmy'} na {main_plat}")]
        for g in r.get("g", []):
            if g in gp.GENRES and (main_plat, gp.GENRES[g][0]) in gp.genre_pages:
                links.append((f"/{ps}/{gp.GENRES[g][0]}/", f"{gp.GENRES[g][1]} na {main_plat}"))
        links.append((f"/{BASE}/", "Inne tytuły: gdzie obejrzeć"))
        ext = (f'<p class="ext">Ocena na <a href="https://www.imdb.com/title/{e(r["imdb"])}/" target="_blank" rel="noopener nofollow">IMDb ↗</a></p>'
               if r.get("imdb") else "")
        body += sec("Zobacz też", gp.chips(links) + ext)

        # --- data zmiany tylko przy istotnej zmianie: dostępność, dane o tytule, nowy rekord w TOP 10
        # (rosnący licznik dni i chwilowe miejsce w rankingu nie przesuwają lastmod)
        facts_sig = [t, plats, slug in gone, r.get("u"), r.get("r"), r.get("g"), meta,
                     {c: (h["first"], h["best"]) for c, h in (log.get(key) or {}).items()}]
        sig = hashlib.md5(json.dumps(facts_sig, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
        if p.get("sig") != sig:
            p["sig"], p["changed"] = sig, today
        lastmod[path] = p["changed"]
        body += f'<p class="updated">Dostępność sprawdzamy codziennie. Ostatnia zmiana dostępności lub danych o tytule: {day(p["changed"], year=True)}.</p>'

        desc = (f'Gdzie obejrzeć {kind} „{t}” ({r["y"]})? '
                + (f'Obecnie brak w abonamentach.' if slug in gone else f'W abonamencie na {join(plats)}.')
                + (f' Reżyseria: {", ".join(meta["directors"][:2])}.' if meta.get("directors") else "")
                + (f' W obsadzie: {", ".join(meta["cast"][:3])}.' if meta.get("cast") else ""))

        ld = {"@context": "https://schema.org", "@type": "TVSeries" if r["typ"] == "serial" else "Movie",
              "name": t, "url": gp.SITE + path}
        if r.get("ot"): ld["alternateName"] = r["ot"]
        if meta.get("premiere"): ld["datePublished"] = meta["premiere"]
        if r.get("g"): ld["genre"] = r["g"]
        if meta.get("directors"): ld["director"] = [{"@type": "Person", "name": n} for n in meta["directors"]]
        if meta.get("cast"): ld["actor"] = [{"@type": "Person", "name": n} for n in meta["cast"]]
        if meta.get("seasons"): ld["numberOfSeasons"] = meta["seasons"]
        if r.get("imdb"): ld["sameAs"] = f'https://www.imdb.com/title/{r["imdb"]}/'

        gp.add(path, f"{t} – gdzie obejrzeć? {Kind} ({r['y']})", desc, f"{t} – gdzie obejrzeć?", intro, body,
               [gp.HOME, ("Gdzie obejrzeć", f"/{BASE}/"), (t, path)],
               main_ld=ld, footer_date="", cta="Przeszukaj całą bazę →")

    # ---------- lista stron ----------
    def li(slug):
        r = rows_by_slug[slug]
        tags = "".join(f'<span class="tag" data-p="{e(p)}">{e(p)}</span>' for p in r["p"]) if slug not in gone else ""
        badge = ' <span class="badge">SERIAL</span>' if r["typ"] == "serial" else ""
        return (f'<li><div class="ib"><a class="ti" href="/{BASE}/{slug}/">{e(r["t"])}</a><span class="yr">{r["y"]}</span>{badge}'
                f'<div class="tags">{tags}</div></div></li>')

    body = ""
    for title, group in (("Polskie filmy i seriale", [s for s in order if is_polish(rows_by_slug[s])]),
                         ("Premiery", [s for s in order if not is_polish(rows_by_slug[s])])):
        if group:
            body += sec(title, f'<ol class="list plain">{"".join(li(s) for s in group)}</ol>', "od najnowszej premiery")
    if pages:
        gp.add(f"/{BASE}/", "Gdzie obejrzeć: premiery i polskie tytuły",
               "Gdzie obejrzeć najnowsze premiery i polskie filmy oraz seriale: platforma, obsada i miejsca w rankingach TOP 10.",
               "Gdzie obejrzeć: premiery i polskie tytuły",
               "Tytuły z bieżących rankingów TOP 10: przy każdym platforma, na której jest w&nbsp;abonamencie, i&nbsp;podstawowe informacje.",
               body, [gp.HOME, ("Gdzie obejrzeć", f"/{BASE}/")])
        lastmod[f"/{BASE}/"] = max(lastmod.values())

    with open(REGISTRY, "w", encoding="utf-8", newline="") as f:
        json.dump(reg, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"strony tytułów: {len(pages)} (bez abonamentu: {len(gone)})")
    return lastmod
