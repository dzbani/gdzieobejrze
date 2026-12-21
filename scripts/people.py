"""Reżyserzy i obsada tytułów do wyszukiwarki: people.json (doczytywany dopiero przy szukaniu).

Jeden tytuł w jednej linii: "klucz": [[reżyserzy], [obsada]] — dzięki temu codzienne zmiany
w gicie są małe. Klucz to numer IMDb, a gdy go brak: typ|rok|tytuł (tak samo składa go index.html).
Uruchomiony samodzielnie buduje plik z .cache/catalog.json i obecnej bazy.
"""
import json, os
import catalog

PEOPLE = os.path.join(catalog.ROOT, "people.json")
MAX_DIRECTORS, MAX_CAST = 3, 10


def key(r):
    return r.get("imdb") or f'{r["typ"]}|{r["y"]}|{r["t"]}'


def pick(credits):
    """Z listy JustWatch [{role, name}] wybiera [reżyserzy, obsada] bez powtórek."""
    out = []
    for role, limit in (("DIRECTOR", MAX_DIRECTORS), ("ACTOR", MAX_CAST)):
        names = [(p.get("name") or "").strip() for p in credits or [] if p.get("role") == role]
        out.append(list(dict.fromkeys(n for n in names if n))[:limit])
    return out


def write(pairs):
    """pairs: (wiersz bazy, credits). Tytuł bez danych w tym pobraniu zachowuje poprzednie."""
    pairs = list(pairs)
    try:
        with open(PEOPLE, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    out = {}
    for row, credits in pairs:
        k = key(row)
        v = pick(credits)
        if not any(v):
            v = old.get(k)
        if v:
            out[k] = v
    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    with open(PEOPLE, "w", encoding="utf-8", newline="\n") as f:
        f.write("{\n" + ",\n".join(dumps(k) + ":" + dumps(out[k]) for k in sorted(out)) + "\n}\n")
    print("osoby: tytułów z obsadą lub reżyserem:", len(out), "z", len(pairs))


if __name__ == "__main__":
    data_dir = os.environ.get("DATA_DIR") or os.path.join(catalog.ROOT, ".cache")
    with open(os.path.join(data_dir, "catalog.json"), encoding="utf-8") as f:
        cat = json.load(f)
    by_imdb, by_name = {}, {}
    for e in cat:
        c = e["node"]["content"]
        typ = "film" if e["node"]["objectType"] == "MOVIE" else "serial"
        imdb = (c.get("externalIds") or {}).get("imdbId")
        if imdb:
            by_imdb[(typ, imdb)] = c.get("credits")
        by_name[(typ, c.get("originalReleaseYear"), c["title"].strip())] = c.get("credits")
    write([(r, by_imdb.get((r["typ"], r.get("imdb"))) or by_name.get((r["typ"], r["y"], r["t"])))
           for r in catalog.read_db()])
