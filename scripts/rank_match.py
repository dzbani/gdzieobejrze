"""Dopasowanie tytułów z rankingów (FlixPatrol, aplikacje) do rekordów bazy.

Używane przez wklej_ranking.py (raport przy wklejaniu) i refresh.py (właściwe wpisanie miejsc).
Kolejność prób: alias ręczny/IMDb -> tytuł dokładny -> bez rodzajnika/znaków -> początek przed „:” -> podobieństwo.
"""
import difflib, json, os, re, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALIAS_PATH = os.path.join(ROOT, "top_aliasy.json")


def norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower().replace("ł", "l"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


_ART = re.compile(r"^(the|a|an)\s+")


def loose(s):
    return _ART.sub("", norm(s))


def load_aliases():
    """top_aliasy.json: {"nazwa z rankingu": "tytuł w bazie" albo "tt1234567" (IMDb)}."""
    if not os.path.exists(ALIAS_PATH):
        return {}
    d = json.load(open(ALIAS_PATH, encoding="utf-8"))
    return {norm(k): v for k, v in d.items() if not k.startswith("_")}


def _best(hit):
    return sorted(hit, key=lambda r: -(r.get("y") or 0))[0]


def match_title(title, pool, aliases=None):
    """Zwraca (rekord, sposób) albo (None, None). pool = rekordy bazy tej platformy i typu."""
    aliases = load_aliases() if aliases is None else aliases
    n = norm(title)
    al = aliases.get(n)
    if al:
        if re.fullmatch(r"tt\d+", al):
            hit = [r for r in pool if r.get("imdb") == al]
        else:
            na = norm(al)
            hit = [r for r in pool if norm(r["t"]) == na or norm(r.get("ot")) == na]
        if hit:
            return _best(hit), "alias"
    hit = [r for r in pool if norm(r["t"]) == n or norm(r.get("ot")) == n]
    if hit:
        return _best(hit), "dokładny"
    l = loose(title)
    hit = [r for r in pool if loose(r["t"]) == l or loose(r.get("ot")) == l]
    if hit:
        return _best(hit), "bez rodzajnika"
    # „Tytuł: podtytuł” w rankingu a krótszy tytuł w bazie (i odwrotnie) — tylko gdy jednoznaczne
    head = re.split(r"\s*[:\-–—]\s+", title, maxsplit=1)[0]
    if head != title and len(norm(head)) >= 4:
        hn = loose(head)
        hit = [r for r in pool if loose(r["t"]) == hn or loose(r.get("ot")) == hn]
        if len(hit) == 1:
            return hit[0], "początek tytułu"
    # bardzo podobne napisy (literówki, apostrofy, „&”) — wysoki próg, żeby nie zgadywać
    best, score = None, 0.0
    for r in pool:
        for cand in (r["t"], r.get("ot") or ""):
            if not cand:
                continue
            s = difflib.SequenceMatcher(None, l, loose(cand)).ratio()
            if s > score:
                best, score = r, s
    if best is not None and score >= 0.92:
        return best, "podobny %.2f" % score
    return None, None
