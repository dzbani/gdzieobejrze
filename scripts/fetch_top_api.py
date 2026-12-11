"""Pobiera oficjalne TOP 10 platform w Polsce z Streaming Availability API (Movie of the Night).

Klucz: zmienna środowiskowa STREAMING_AVAILABILITY_KEY (na Windows także z rejestru użytkownika).
Wynik: <DATA_DIR>/top_api.json — {"date": "RRRR-MM-DD", "n": {"film": [{"imdb","t","ot","y"}...], "serial": [...]}, ...}
Litery platform: n=Netflix, p=Prime Video, d=Disney+, h=HBO Max, c=Canal+ (SkyShowtime nie ma rankingu w API).
Nigdy nie kończy się błędem (żeby nie zatrzymać aktualizacji bazy): przy problemie wypisuje UWAGA i zostawia stary plik.
Zużycie: 10 zapytań na uruchomienie (limit planu darmowego: 1000/miesiąc, czyli 3 uruchomienia dziennie = ok. 930).
"""
import datetime, json, os, sys, urllib.error, urllib.parse, urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(ROOT, ".cache")
OUT = os.path.join(DATA_DIR, "top_api.json")
SERVICES = {"n": "netflix", "p": "prime", "d": "disney", "h": "hbo", "c": "canalplus"}
TYPES = {"film": "movie", "serial": "series"}


def get_key():
    key = ""
    if os.name == "nt":   # rejestr jest zawsze aktualny, a środowisko starego procesu bywa nieświeże
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                key = str(winreg.QueryValueEx(k, "STREAMING_AVAILABILITY_KEY")[0]).strip()
        except OSError:
            pass
    return key or os.environ.get("STREAMING_AVAILABILITY_KEY", "").strip()


def main():
    key = get_key()
    if not key:
        print("UWAGA top_api: brak klucza STREAMING_AVAILABILITY_KEY — pomijam ranking z API.")
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    out = {"date": datetime.date.today().isoformat()}
    ok = 0
    for L, svc in SERVICES.items():
        out[L] = {}
        for typ, st in TYPES.items():
            q = urllib.parse.urlencode({"country": "pl", "service": svc, "show_type": st})
            req = urllib.request.Request("https://api.movieofthenight.com/v4/shows/top?" + q,
                                         headers={"X-API-Key": key, "user-agent": "GdzieObejrze ranking"})
            try:
                data = json.load(urllib.request.urlopen(req, timeout=40))
            except urllib.error.HTTPError as e:
                print("UWAGA top_api: %s %s -> HTTP %s" % (svc, st, e.code))
                continue
            except Exception as e:
                print("UWAGA top_api: %s %s -> %s" % (svc, st, e))
                continue
            items = data if isinstance(data, list) else data.get("shows", [])
            out[L][typ] = [{"imdb": s.get("imdbId"), "t": s.get("title"), "ot": s.get("originalTitle"),
                            "y": s.get("releaseYear") or s.get("firstAirYear")} for s in items[:10]]
            ok += 1
            print("top_api: %s %s — %d pozycji" % (svc, st, len(items)))
    if ok < 5:
        print("UWAGA top_api: pobrano tylko %d z 10 list — zostawiam poprzedni plik." % ok)
        return
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False)
    print("top_api: zapisano", OUT)


if __name__ == "__main__":
    main()
