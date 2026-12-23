"""Generuje statyczne strony katalogu (SEO) z bazy w data.json.

Strony: /<platforma>/ (centrum), /<platforma>/filmy/, /<platforma>/seriale/,
/<platforma>/<gatunek>/, /najlepsze-filmy/, /najlepsze-seriale/, /nowosci/.
Uzupełnia też obszar nawigacji w index.html (między znacznikami NAV-START / NAV-END)
i zapisuje pełny sitemap.xml. Uruchamiać po scripts/refresh.py.
"""
import json, re, os, sys, html, datetime, shutil
import catalog
import title_pages

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
SITE = "https://gdzieobejrze.pl"
TODAY_D = datetime.date.today()
TODAY = TODAY_D.isoformat()
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
              "sierpnia", "września", "października", "listopada", "grudnia"]
MONTHS_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec",
              "sierpień", "wrzesień", "październik", "listopad", "grudzień"]
STAN = f"{TODAY_D.day} {MONTHS_GEN[TODAY_D.month - 1]} {TODAY_D.year}"
MON_YEAR = f"{MONTHS_NOM[TODAY_D.month - 1]} {TODAY_D.year}"
YEAR = TODAY_D.year

# (nazwa w bazie, katalog, litera linku/rankingu, nazwa w tytułach)
PLATS = [
    ("Netflix", "netflix", "n"),
    ("Prime Video", "prime-video", "p"),
    ("Disney+", "disney-plus", "d"),
    ("HBO Max", "hbo-max", "h"),
    ("Canal+", "canal-plus", "c"),
    ("SkyShowtime", "skyshowtime", "s"),
]
PREFIX = {
    "n": "https://www.netflix.com/title/",
    "p": "https://app.primevideo.com/detail?gti=amzn1.dv.gti.",
    "d": "https://www.disneyplus.com/browse/entity-",
    "h": "https://play.hbomax.com/",
    "c": "https://www.canalplus.com/pl/",
    "s": "https://www.skyshowtime.com/pl/stream/",
}
LETTER = {p: l for p, _, l in PLATS}
SLUG = {p: s for p, s, _ in PLATS}

# gatunek w bazie -> (katalog, nazwa grupy w tytule, zdanie do opisu)
GENRES = {
    "Dramat": ("dramaty", "Dramaty", "dramaty"),
    "Komedia": ("komedie", "Komedie", "komedie"),
    "Thriller": ("thrillery", "Thrillery", "thrillery"),
    "Dokumentalny": ("dokumenty", "Dokumenty", "filmy i seriale dokumentalne"),
    "Akcja & Przygoda": ("akcja-i-przygoda", "Filmy akcji i przygodowe", "filmy i seriale akcji i przygodowe"),
    "Kryminał": ("kryminaly", "Kryminały", "kryminały"),
    "Romans": ("romanse", "Romanse", "romanse"),
    "Sci-Fi": ("sci-fi", "Sci-Fi", "filmy i seriale science fiction"),
    "Dzieci & Rodzinny": ("dla-dzieci-i-rodzin", "Filmy i seriale dla dzieci i rodzin", "filmy i seriale dla dzieci i rodzin"),
    "Fantasy": ("fantasy", "Fantasy", "filmy i seriale fantasy"),
    "Animacja": ("animacje", "Animacje", "animacje"),
    "Horror": ("horrory", "Horrory", "horrory"),
    "Historyczny": ("historyczne", "Filmy i seriale historyczne", "filmy i seriale historyczne"),
    "Wojenny & Militarny": ("wojenne", "Filmy i seriale wojenne", "filmy i seriale wojenne"),
    "Muzyczny & Musical": ("muzyczne", "Filmy i seriale muzyczne", "filmy i seriale muzyczne"),
}
MIN_VOTES = 5000          # do rankingów „najlepiej oceniane”
GENRE_MIN_TITLES = 20     # tyle tytułów (z oceną) trzeba, żeby powstała strona gatunku

e = html.escape

# ---------- dane ----------
src = open(INDEX, encoding="utf-8").read()
DB = catalog.read_db()
mt = re.search(r'<script type="application/json" id="topsrc">(.*?)</script>', src, re.S)
TOPSRC = json.loads(mt.group(1)) if mt else {}
LATEST_A = max((r["a"] for r in DB if r.get("a")), default=TODAY)

def fw_url(r):
    kind = "serial" if r["typ"] == "serial" else "film"
    if r.get("fw"):
        return f"https://www.filmweb.pl/{kind}/x-x-{r.get('y') or 'x'}-{r['fw']}"
    return "https://www.filmweb.pl/search?query=" + __import__("urllib.parse").parse.quote(r["t"])

def plat_url(r, p):
    k = LETTER[p]
    v = (r.get("u") or {}).get(k)
    if not v:
        return None
    return v if v.startswith("http") else PREFIX[k] + v

def pop_note(p, typ):
    m = (TOPSRC.get(LETTER[p]) or {}).get(typ)
    if m:
        dd = datetime.date.fromisoformat(m["d"])
        if m.get("z") == "api":
            u = m.get("u", 0)
            fill = "" if not u else " · brak 1 tytułu, którego nie ma w źródle danych" if u == 1 else f" · brak {u} tytułów, których nie ma w źródle danych"
            return f"ranking {p} w Polsce, kolejność wg oficjalnej listy platformy · stan na {dd.day} {MONTHS_GEN[dd.month - 1]}{fill}"
        if m.get("z") == "flixpatrol":
            return f"ranking dzienny oglądalności w Polsce wg FlixPatrol · stan na {dd.day} {MONTHS_GEN[dd.month - 1]}"
        return f"ranking {p} w Polsce (z aplikacji) · stan na {dd.day} {MONTHS_GEN[dd.month - 1]}"
    return f"popularność w Polsce wg JustWatch · {STAN}"

def rated(rows, min_votes=MIN_VOTES):
    return [r for r in rows if r.get("r") and r.get("v", 0) >= min_votes]

def by_rating(rows):
    return sorted(rows, key=lambda r: (-r["r"], -r.get("v", 0)))

def plural(n, one, few, many):
    n = abs(n)
    if n == 1: return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14: return few
    return many

def nf(n):
    return f"{n:,}".replace(",", " ")

# ---------- szablon ----------
LOGO = ('<svg class="logo-icon" xmlns="http://www.w3.org/2000/svg" viewBox="16 8 68 84" aria-hidden="true">'
        '<rect x="22" y="14" width="56" height="72" rx="6" fill="#c7431f"/>'
        '<g fill="#211a16"><rect x="29" y="21" width="9" height="9" rx="2"/><rect x="62" y="21" width="9" height="9" rx="2"/>'
        '<rect x="29" y="37" width="9" height="9" rx="2"/><rect x="62" y="37" width="9" height="9" rx="2"/>'
        '<rect x="29" y="69" width="9" height="9" rx="2"/><rect x="62" y="69" width="9" height="9" rx="2"/></g>'
        '<path d="M43 44 l18 9 l-18 9 z" fill="#f4f1ec"/></svg>')
FAVICON = ("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='16 8 68 84'><rect x='22' y='14' width='56' height='72' rx='6' fill='%23c7431f'/>"
           "<rect x='29' y='21' width='9' height='9' rx='2' fill='%23211a16'/><rect x='62' y='21' width='9' height='9' rx='2' fill='%23211a16'/>"
           "<rect x='29' y='37' width='9' height='9' rx='2' fill='%23211a16'/><rect x='62' y='37' width='9' height='9' rx='2' fill='%23211a16'/>"
           "<rect x='29' y='69' width='9' height='9' rx='2' fill='%23211a16'/><rect x='62' y='69' width='9' height='9' rx='2' fill='%23211a16'/>"
           "<path d='M43 44 l18 9 l-18 9 z' fill='%23f4f1ec'/></svg>")

def top_nav():
    items = "".join(f'<a href="/{s}/">{e(p)}</a>' for p, s, _ in PLATS)
    return (f'<nav class="topnav" aria-label="Platformy">{items}'
            '<a href="/nowosci/">Nowości</a><a href="/najlepsze-filmy/">Najlepsze filmy</a><a href="/najlepsze-seriale/">Najlepsze seriale</a></nav>')

def item_li(r, rank=None, show_plats=True, own=False):
    t = e(r["t"])
    meta = []
    if r.get("g"): meta.append(e(", ".join(r["g"][:3])))
    if r.get("rt"): meta.append(f'{r["rt"]} min')
    if r.get("c"): meta.append(e(r["c"]))
    badge = ' <span class="badge">SERIAL</span>' if r["typ"] == "serial" else ""
    tags = ""
    if show_plats:
        tl = []
        for p in r["p"]:
            u = plat_url(r, p)
            if u:
                tl.append(f'<a class="tag tag-link" data-p="{e(p)}" href="{e(u)}" target="_blank" rel="noopener nofollow">{e(p)} ↗</a>')
            else:
                tl.append(f'<span class="tag" data-p="{e(p)}">{e(p)}</span>')
        tags = f'<div class="tags">{"".join(tl)}</div>'
    if r.get("r"):
        pill = f'{r["r"]:.1f}'
        if r.get("imdb"):
            pill = f'<a class="rating-pill" href="https://www.imdb.com/title/{e(r["imdb"])}/" target="_blank" rel="noopener nofollow" title="Zobacz na IMDb">{pill}</a>'
        else:
            pill = f'<span class="rating-pill">{pill}</span>'
    else:
        pill = '<span class="yr">—</span>'
    rk = f'<span class="rk">{rank}.</span>' if rank else '<span class="rk"></span>'
    meta_html = f'<div class="meta">{" · ".join(meta)}</div>' if meta else ""
    page_path = OWN.get(title_pages.own_key(r)) if own else None
    link = (f'<a class="ti" href="{page_path}">{t}</a>' if page_path
            else f'<a class="ti" href="{e(fw_url(r))}" target="_blank" rel="noopener nofollow">{t}</a>')
    return (f'<li>{rk}<div class="ib">{link}'
            f'<span class="yr">{r.get("y") or ""}</span>{badge}{meta_html}{tags}</div>{pill}</li>')

def section(title, note, rows, numbered=True, show_plats=True, sid=None, own=False):
    if not rows: return ""
    lis = "".join(item_li(r, (r.get("_rk") or i + 1) if numbered else None, show_plats, own) for i, r in enumerate(rows))
    idattr = f' id="{sid}"' if sid else ""
    note_html = f'<span class="sec-note">{e(note)}</span>' if note else ""
    return (f'<section class="sec"{idattr}><div class="sec-head"><h2>{e(title)}</h2>{note_html}</div>'
            f'<ol class="list{" plain" if not numbered else ""}">{lis}</ol></section>')

def chips(links):
    return '<div class="chips">' + "".join(f'<a class="chip" href="{e(h)}">{e(t)}</a>' for h, t in links) + "</div>"

def page(path, title, desc, h1, intro_html, body_html, crumbs, itemlist=None, main_ld=None, footer_date=None, cta=None):
    url = f"{SITE}{path}"
    full_title = f"{title} | Gdzie Obejrzę" if len(title) <= 46 else title
    bc = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE + h} for i, (n, h) in enumerate(crumbs)]}
    ld = [bc]
    page_ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": h1, "url": url,
               "description": desc, "inLanguage": "pl-PL", "isPartOf": {"@type": "WebSite", "name": "Gdzie Obejrzę", "url": SITE + "/"},
               "dateModified": TODAY}
    if itemlist:
        page_ld["mainEntity"] = {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": r["t"]} for i, r in enumerate(itemlist[:10])]}
    ld.append(main_ld or page_ld)
    crumb_html = " › ".join(
        (f'<a href="{e(h)}">{e(n)}</a>' if i < len(crumbs) - 1 else f'<span>{e(n)}</span>') for i, (n, h) in enumerate(crumbs))
    jsonld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    return f"""<!DOCTYPE html>
<html lang="pl">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full_title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta name="robots" content="index, follow, max-image-preview:large">
<link rel="icon" href="{FAVICON}">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#211a16">
<meta property="og:type" content="website">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:locale" content="pl_PL">
<meta property="og:site_name" content="Gdzie Obejrzę">
<meta property="og:image" content="{SITE}/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{SITE}/og-image.png">
{jsonld}
<link rel="stylesheet" href="/lista.css">
<script>(function(){{try{{var s=localStorage.getItem('theme');if(s==='dark'||s==='light')document.documentElement.setAttribute('data-theme',s);}}catch(e){{}}}})();</script>
<header class="top">
  <a class="brand" href="/" aria-label="Gdzie Obejrzę — strona główna">{LOGO}<span>Gdzie<br>Obejrzę</span></a>
  <form class="find" action="/" method="get" role="search"><input type="search" name="q" placeholder="Szukaj filmu lub serialu…" aria-label="Szukaj tytułu"><button type="submit">Szukaj</button></form>
</header>
{top_nav()}
<main>
  <p class="crumbs">{crumb_html}</p>
  <h1>{e(h1)}</h1>
  <p class="intro">{intro_html}</p>
{body_html}
  <p class="cta"><a class="btn" href="/">{cta or f"Przeszukaj całą bazę ({nf(len(DB))} tytułów) →"}</a></p>
</main>
<footer>
  <strong>Gdzie Obejrzę</strong> &mdash; niezależny, bezpłatny katalog filmów i seriali dostępnych w&nbsp;abonamencie na Netflix, Prime Video, Disney+, HBO Max, Canal+ i&nbsp;SkyShowtime w&nbsp;Polsce. Dane z&nbsp;<a href="https://www.justwatch.com/pl" target="_blank" rel="noopener">JustWatch</a>, oceny z&nbsp;IMDb{f", stan na {STAN}" if footer_date is None else footer_date}. Rankingi TOP 10 platform pochodzą z&nbsp;<a href="https://www.movieofthenight.com/about/api" target="_blank" rel="noopener">Streaming Availability API by Movie of the Night</a>, z&nbsp;<a href="https://flixpatrol.com" target="_blank" rel="noopener">FlixPatrol</a>, wprost z&nbsp;aplikacji platform albo z&nbsp;JustWatch (źródło widać przy rankingu). Strona nie jest powiązana z&nbsp;żadną z&nbsp;platform. Błędy i&nbsp;uwagi: <a href="mailto:mb@daybyday.today">mb@daybyday.today</a>.<br>
  <button type="button" class="linkbtn" id="consentSettings">Zmień ustawienia statystyk</button>
  <p class="footer-copy">&copy; gdzieobejrze.pl</p>
</footer>
<div class="consent" id="consent" role="dialog" aria-live="polite" aria-label="Zgoda na statystyki" hidden>
  <p>Czy możemy liczyć odwiedziny w&nbsp;Google Analytics? Używa to plików cookie. Bez zgody strona działa tak samo.</p>
  <div class="c-btns"><button type="button" class="c-no" id="consentNo">Nie, dziękuję</button><button type="button" class="c-yes" id="consentYes">Akceptuję</button></div>
</div>
<script src="/consent.js" defer></script>
</html>
"""

# ---------- strony ----------
pages = {}   # ścieżka -> html
def add(path, *a, **k):
    pages[path] = page(path, *a, **k)

def names(rows, n=3):
    return ", ".join(r["t"] for r in rows[:n])

HOME = ("Gdzie Obejrzę", "/")
all_links_cache = {}

def plat_rows(p, typ=None):
    return [r for r in DB if p in r["p"] and (typ is None or r["typ"] == typ)]

def popular(p, typ):
    L = LETTER[p]
    rows = sorted([r for r in DB if r["typ"] == typ and (r.get("kp") or {}).get(L)], key=lambda r: r["kp"][L])[:10]
    return [dict(r, _rk=r["kp"][L]) for r in rows]

def newest(rows, days=14, limit=20):
    from_d = (datetime.date.fromisoformat(LATEST_A) - datetime.timedelta(days=days)).isoformat()
    out = [r for r in rows if r.get("a") and r["a"] > from_d]
    return sorted(out, key=lambda r: (r["a"], r.get("r") or 0), reverse=True)[:limit]

def genre_list(p):
    out = []
    rows = plat_rows(p)
    for g, (slug, label, phrase) in GENRES.items():
        gr = [r for r in rows if g in r.get("g", []) and r.get("r") and r.get("v", 0) >= 1000]
        if len(gr) >= GENRE_MIN_TITLES:
            out.append((g, slug, label, phrase, gr))
    return out

# tytuły z własną stroną „gdzie obejrzeć”: listy TOP 10 linkują do niej zamiast do Filmwebu
TITLES = title_pages.prepare(sys.modules[__name__])
OWN = TITLES["own"]

genre_pages = {}   # (platforma, slug) -> ...
for p, ps, L in PLATS:
    films, series = plat_rows(p, "film"), plat_rows(p, "serial")
    gl = genre_list(p)
    genre_chips = chips([(f"/{ps}/{slug}/", f"{label}") for g, slug, label, phrase, gr in gl])
    pf, psr = popular(p, "film"), popular(p, "serial")
    nw = newest(plat_rows(p))
    bf, bs = by_rating(rated(films))[:50], by_rating(rated(series))[:50]

    # --- centrum platformy
    body = (section(f"TOP 10 filmów na {p} teraz w Polsce", pop_note(p, "film"), pf, sid="top-filmy", own=True)
            + section(f"TOP 10 seriali na {p} teraz w Polsce", pop_note(p, "serial"), psr, sid="top-seriale", own=True)
            + section(f"Nowo dodane na {p}", "ostatnie 2 tygodnie", nw, numbered=False, sid="nowosci")
            + f'<section class="sec"><div class="sec-head"><h2>Więcej z {e(p)}</h2></div>'
              + chips([(f"/{ps}/filmy/", f"Filmy na {p}"), (f"/{ps}/seriale/", f"Seriale na {p}")]) + genre_chips + '</section>')
    intro = (f'Na {e(p)} w&nbsp;Polsce można obejrzeć w&nbsp;ramach abonamentu <strong>{nf(len(films))}</strong> '
             f'{plural(len(films), "film", "filmy", "filmów")} i&nbsp;<strong>{nf(len(series))}</strong> '
             f'{plural(len(series), "serial", "seriale", "seriali")} (stan na {STAN}). '
             + (f'Najpopularniejsze teraz filmy to {e(names(pf))}, a&nbsp;seriale: {e(names(psr))}. ' if pf and psr else '')
             + 'Poniżej rankingi popularności, nowości i&nbsp;skróty do list najlepiej ocenianych tytułów.')
    add(f"/{ps}/", f"{p} – co obejrzeć? TOP 10, nowości i najlepsze tytuły",
        f"Co obejrzeć na {p} w Polsce? TOP 10 filmów i seriali, nowości oraz najlepiej oceniane tytuły. {nf(len(films))} filmów i {nf(len(series))} seriali, stan na {STAN}.",
        f"{p}: co obejrzeć? TOP 10 i nowości", intro, body, [HOME, (p, f"/{ps}/")], itemlist=pf)

    # --- filmy / seriale
    for typ, rows, best, pop, kind_pl, kind_one in (("film", films, bf, pf, "Filmy", "film"), ("serial", series, bs, psr, "Seriale", "serial")):
        sub = "filmy" if typ == "film" else "seriale"
        if not rows: continue
        body = (section(f"TOP 10 {sub} na {p} teraz w Polsce", pop_note(p, typ), pop, sid="top", own=True)
                + section(f"Najlepiej oceniane {sub} na {p}", f"ranking IMDb · min. {nf(MIN_VOTES)} głosów", best, sid="najlepsze")
                + section(f"Nowo dodane {sub} na {p}", "ostatnie 2 tygodnie", newest(rows), numbered=False, sid="nowosci")
                + f'<section class="sec"><div class="sec-head"><h2>Zobacz też</h2></div>'
                  + chips([(f"/{ps}/", f"{p} – centrum"), (f"/{ps}/{'seriale' if typ == 'film' else 'filmy'}/", f"{'Seriale' if typ == 'film' else 'Filmy'} na {p}")]) + genre_chips + '</section>')
        intro = (f'{kind_pl} na {e(p)} dostępne w&nbsp;abonamencie w&nbsp;Polsce: <strong>{nf(len(rows))}</strong> '
                 f'{plural(len(rows), kind_one, "tytuły", "tytułów")} (stan na {STAN}). '
                 + (f'Najlepiej oceniane w&nbsp;IMDb to {e(names(best))}. ' if best else '')
                 + (f'Teraz najpopularniejsze: {e(names(pop))}. ' if pop else '')
                 + 'Lista odświeża się codziennie, a&nbsp;przyciski przy tytułach otwierają film lub serial na platformie.')
        add(f"/{ps}/{sub}/", f"{kind_pl} na {p}: najlepsze i popularne ({MON_YEAR})",
            f"{kind_pl} na {p} w Polsce: TOP 10 popularnych, ranking najlepiej ocenianych (IMDb) i nowości. {nf(len(rows))} tytułów w abonamencie, stan na {STAN}.",
            f"{kind_pl} na {p}: najlepsze i popularne", intro, body, [HOME, (p, f"/{ps}/"), (f"{kind_pl} na {p}", f"/{ps}/{sub}/")], itemlist=best)

    # --- gatunki
    for g, slug, label, phrase, gr in gl:
        top = by_rating(rated(gr, 2000) if len(rated(gr, 2000)) >= 15 else gr)[:50]
        others = [(f"/{ps}/{s2}/", l2) for g2, s2, l2, ph2, gr2 in gl if s2 != slug]  # wszystkie: każdy gatunek ma tyle samo linków
        body = (section(f"{label} na {p}: najlepiej oceniane", "ranking IMDb", top, sid="najlepsze")
                + f'<section class="sec"><div class="sec-head"><h2>Zobacz też</h2></div>'
                  + chips([(f"/{ps}/", f"{p} – centrum"), (f"/{ps}/filmy/", f"Filmy na {p}"), (f"/{ps}/seriale/", f"Seriale na {p}")] + others) + '</section>')
        intro = (f'Najlepiej oceniane {e(phrase)} na {e(p)} w&nbsp;Polsce (abonament). W&nbsp;katalogu jest ich <strong>{nf(len(gr))}</strong>; '
                 f'na szczycie rankingu IMDb: {e(names(top))}. Stan na {STAN}.')
        genre_pages[(p, slug)] = True
        add(f"/{ps}/{slug}/", f"{label} na {p}: najlepiej oceniane ({YEAR})",
            f"{label} na {p}: ranking najlepiej ocenianych tytułów w IMDb dostępnych w abonamencie w Polsce. {nf(len(gr))} tytułów, stan na {STAN}.",
            f"{label} na {p}: najlepiej oceniane", intro, body, [HOME, (p, f"/{ps}/"), (f"{label} na {p}", f"/{ps}/{slug}/")], itemlist=top)

# --- najlepsze filmy / seriale (wszystkie platformy)
for typ, sub, kind_pl, path in (("film", "filmów", "filmy", "/najlepsze-filmy/"), ("serial", "seriali", "seriale", "/najlepsze-seriale/")):
    rows = [r for r in DB if r["typ"] == typ]
    top = by_rating(rated(rows, 20000))[:100]
    plat_chips = chips([(f"/{ps}/{'filmy' if typ == 'film' else 'seriale'}/", f"{kind_pl.capitalize()} na {p}") for p, ps, L in PLATS])
    body = (section(f"Ranking najlepszych {sub} w abonamencie", f"IMDb · min. 20 tys. głosów · stan na {STAN}", top, sid="ranking")
            + f'<section class="sec"><div class="sec-head"><h2>Według platform</h2></div>{plat_chips}</section>')
    intro = (f'Najlepiej oceniane {kind_pl} z&nbsp;oceną IMDb, które można obejrzeć w&nbsp;Polsce w&nbsp;abonamencie na Netflix, Prime Video, Disney+, HBO Max, Canal+ i&nbsp;SkyShowtime. '
             f'Do rankingu wchodzą tytuły z&nbsp;co najmniej 20&nbsp;tys. głosów, żeby ocena była wiarygodna. Na czele: {e(names(top))}.')
    add(path, f"Najlepsze {kind_pl} w abonamencie: ranking IMDb ({YEAR})",
        f"Ranking najlepszych {sub} dostępnych w Polsce na Netflix, Prime Video, Disney+, HBO Max, Canal+ i SkyShowtime. Top 100 wg ocen IMDb, stan na {STAN}.",
        f"Najlepsze {kind_pl} w abonamencie: ranking IMDb", intro, body,
        [HOME, (f"Najlepsze {kind_pl}", path)], itemlist=top)

# --- nowości
fresh = newest(DB, days=21, limit=200)
if len(fresh) >= 5:
    groups = {}
    for r in fresh: groups.setdefault(r["a"], []).append(r)
    body = ""
    for d in sorted(groups, reverse=True):
        dd = datetime.date.fromisoformat(d)
        body += section(f"Dodane {dd.day} {MONTHS_GEN[dd.month - 1]}", f"{len(groups[d])} {plural(len(groups[d]), 'tytuł', 'tytuły', 'tytułów')}", groups[d], numbered=False)
    body += '<section class="sec"><div class="sec-head"><h2>Nowości według platform</h2></div>' + chips([(f"/{ps}/", f"{p}") for p, ps, L in PLATS]) + '</section>'
    intro = (f'Filmy i&nbsp;seriale, które w&nbsp;ostatnich tygodniach pojawiły się w&nbsp;abonamencie na Netflix, Prime Video, Disney+, HBO Max, Canal+ i&nbsp;SkyShowtime w&nbsp;Polsce. '
             f'W&nbsp;ciągu 3&nbsp;tygodni dodano <strong>{len(fresh)}</strong> {plural(len(fresh), "tytuł", "tytuły", "tytułów")}. Stan na {STAN}.')
    add("/nowosci/", "Nowości na Netflix, HBO Max i Prime Video – ostatnie tygodnie",
        f"Co nowego w abonamencie? {len(fresh)} filmów i seriali dodanych w ostatnich 3 tygodniach na Netflix, Prime Video, Disney+, HBO Max, Canal+ i SkyShowtime. Stan na {STAN}.",
        "Nowości w abonamencie: co dodano w ostatnich tygodniach", intro, body, [HOME, ("Nowości", "/nowosci/")], itemlist=fresh)

# --- strony tytułów „gdzie obejrzeć”
LASTMOD = title_pages.build(sys.modules[__name__], TITLES)

# ---------- zapis ----------
OUT_DIRS = sorted({p.strip("/").split("/")[0] for p in pages})
manifest_path = os.path.join(ROOT, "scripts", "generated_dirs.json")
old_dirs = json.load(open(manifest_path, encoding="utf-8")) if os.path.exists(manifest_path) else []
for d in set(old_dirs) | set(OUT_DIRS):           # usuń stare wygenerowane strony, które już nie powstają
    shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
for path, content in pages.items():
    fp = os.path.join(ROOT, path.strip("/"), "index.html")
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    open(fp, "w", encoding="utf-8", newline="").write(content)
json.dump(OUT_DIRS, open(manifest_path, "w", encoding="utf-8", newline=""), ensure_ascii=False)

# sitemap
urls = [("/", "daily")] + [(p, "daily") for p in sorted(pages)]
sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
for p, cf in urls:
    sm.append(f"  <url>\n    <loc>{SITE}{p}</loc>\n    <lastmod>{LASTMOD.get(p, TODAY)}</lastmod>\n    <changefreq>{cf}</changefreq>\n  </url>")
sm.append("</urlset>\n")
open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8", newline="").write("\n".join(sm))

# nawigacja w index.html (statyczne linki dla wyszukiwarek) + treść bez JavaScriptu
def nav_html():
    out = ['<div class="cat-nav-grid">']
    for p, ps, L in PLATS:
        out.append(f'<div><h3><a href="/{ps}/">{e(p)}</a></h3><ul>'
                   f'<li><a href="/{ps}/filmy/">Filmy na {e(p)}</a></li><li><a href="/{ps}/seriale/">Seriale na {e(p)}</a></li>')
        for g, slug, label, phrase, gr in genre_list(p)[:4]:
            out.append(f'<li><a href="/{ps}/{slug}/">{e(label)} na {e(p)}</a></li>')
        out.append("</ul></div>")
    out.append('<div><h3>Rankingi</h3><ul><li><a href="/najlepsze-filmy/">Najlepsze filmy</a></li>'
               '<li><a href="/najlepsze-seriale/">Najlepsze seriale</a></li>')
    if "/nowosci/" in pages: out.append('<li><a href="/nowosci/">Nowości w abonamencie</a></li>')
    if "/gdzie-obejrzec/" in pages: out.append('<li><a href="/gdzie-obejrzec/">Gdzie obejrzeć: premiery</a></li>')
    out.append("</ul></div></div>")
    ns = []
    for typ, lab in (("film", "Filmy"), ("serial", "Seriale")):
        top = sorted([r for r in DB if r.get("k") and r["typ"] == typ], key=lambda r: r["k"])[:10]
        if top:
            items = []
            for r in top:
                path = OWN.get(title_pages.own_key(r))
                name = f'<a href="{path}">{e(r["t"])}</a>' if path else e(r["t"])
                items.append(f"<li>{name} ({r.get('y')}) — {e(', '.join(r['p']))}</li>")
            ns.append(f"<h3>TOP 10 w Polsce: {lab.lower()}</h3><ol>" + "".join(items) + "</ol>")
    out.append("<noscript>" + "".join(ns) + "</noscript>")
    return "".join(out)

NAV_RE = re.compile(r"<!--NAV-START-->.*?<!--NAV-END-->", re.S)
TITLES_RE = re.compile(r'(<script type="application/json" id="titles">).*?(</script>)', re.S)
new_src = src
if NAV_RE.search(new_src):
    new_src = NAV_RE.sub(lambda _: "<!--NAV-START-->" + nav_html() + "<!--NAV-END-->", new_src, count=1)
else:
    print("UWAGA: brak znaczników NAV-START/NAV-END w index.html")
# mapa własnych stron tytułów dla linków rysowanych przez JavaScript
own_json = json.dumps(OWN, ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("</", "<\\/")
new_src, found = TITLES_RE.subn(lambda m: m.group(1) + own_json + m.group(2), new_src, count=1)
if not found:
    print("UWAGA: brak bloku id=titles w index.html")
if new_src != src:
    open(INDEX, "w", encoding="utf-8", newline="").write(new_src)
    print("index.html: odświeżono nawigację katalogu i linki do stron tytułów")

print(f"wygenerowano stron: {len(pages)}; katalogi: {', '.join(OUT_DIRS)}")
