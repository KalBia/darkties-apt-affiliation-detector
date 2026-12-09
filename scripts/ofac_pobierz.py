"""Pobieranie listy sankcyjnej OFAC SDN (U.S. Treasury) w formacie „legacy CSV”: SDN.CSV (wpisy), ALT.CSV (aliasy),
SDN_COMMENTS.CSV (ciąg dalszy uwag). Źródło etykiet TrickBot (aliasy z uwag wpisów) i adresów e-mail do A6.4.

Użycie:
    python -I -X utf8 scripts/ofac_pobierz.py <katalog_docelowy>     np. dane/ofac

Struktura: <katalog>/surowe/<plik> (tylko do odczytu) + <katalog>/MANIFEST.csv (sha256, data pobrania).
Lista zmienia się w czasie, a Wayback Machine ma pod tymi adresami tylko przekierowania (CDX, sprawdzone 2026-12-09),
więc kopia pobrana później może mieć inne sumy niż kopia z 2026-12-06 (scripts/expected/ofac.csv); reproduce.py
zgłasza wtedy ostrzeżenie, nie błąd.
"""
import csv, datetime, hashlib, os, stat, sys, time, urllib.request

BAZA = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/"
PLIKI = ["SDN.CSV", "ALT.CSV", "SDN_COMMENTS.CSV"]
UA = {"User-Agent": "research-client"}
POLA = ["plik", "url_zrodlowy", "pobrano_utc", "rozmiar_B", "sha256"]


def http(url, timeout=300):
    for proba in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            print(f"   błąd ({proba + 1}/4): {e}", flush=True)
            time.sleep(10 * (proba + 1))
    raise RuntimeError(f"nie udało się pobrać {url}")


def main():
    cel = sys.argv[1]
    katalog = os.path.join(cel, "surowe")
    os.makedirs(katalog, exist_ok=True)
    wiersze = []
    for nazwa in PLIKI:
        url, lok = BAZA + nazwa, os.path.join(katalog, nazwa)
        if os.path.exists(lok):
            print(f"== {nazwa}: już jest, pomijam pobieranie", flush=True)
            dane = open(lok, "rb").read()
            kiedy = datetime.datetime.fromtimestamp(os.path.getmtime(lok), datetime.timezone.utc)
        else:
            print(f"== {nazwa} <- {url}", flush=True)
            dane = http(url)
            if dane[:15].lower().startswith(b"<!doctype html") or dane[:5].lower().startswith(b"<html"):
                raise RuntimeError(f"{nazwa}: serwer zwrócił stronę HTML zamiast pliku")
            with open(lok, "wb") as f:
                f.write(dane)
            os.chmod(lok, stat.S_IREAD)
            kiedy = datetime.datetime.now(datetime.timezone.utc)
        wiersze.append({"plik": nazwa, "url_zrodlowy": url, "pobrano_utc": kiedy.strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "rozmiar_B": len(dane), "sha256": hashlib.sha256(dane).hexdigest()})
        print(f"   {len(dane)} B, sha256 {wiersze[-1]['sha256'][:16]}…", flush=True)
    with open(os.path.join(cel, "MANIFEST.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=POLA)
        w.writeheader()
        w.writerows(wiersze)
    print(f"MANIFEST: {len(wiersze)} plików", flush=True)


if __name__ == "__main__":
    main()
