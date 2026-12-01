#!/usr/bin/env python3
"""Pobiera nadchodzące koncerty w największych miastach Polski.

Źródła (bez płatnego API, tylko biblioteka standardowa Pythona 3):
  - publiczne strony miesięczne Songkick (JSON-LD schema.org/MusicEvent)
  - publiczne listy koncertów KupBilecik (JSON-LD schema.org/MusicEvent)

Użycie (z katalogu repozytorium albo dowolnego miejsca):

    python3 scripts/update.py

Zapisuje:
    data/concerts.json
    data/concerts.csv

Jeśli pobranie jednego źródła albo miasta się nie uda, skrypt zachowuje
poprzednie dane z tego źródła (bez wydarzeń z przeszłości) i idzie dalej.

Uwaga: Songkick często odpowiada HTTP 406 na zwykłe żądania curl; ten skrypt
używa urllib z nagłówkami przeglądarki i robi krótką przerwę między pobraniami.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
JSON_PATH = DATA_DIR / "concerts.json"
CSV_PATH = DATA_DIR / "concerts.csv"

TZ = ZoneInfo("Europe/Warsaw")
MONTHS_AHEAD = 3  # bieżący miesiąc + 3 kolejne
REQUEST_DELAY_SEC = 0.75
REQUEST_RETRIES = 2
KUPBILECIK_MAX_PAGES = 40

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

PROMOTERS = {
    "winiary bookings",
    "galicja productions",
}

EXCLUDED_VENUES = {
    "stand up lokal",
}

MONTH_SLUG = {
    1: "january",
    2: "february",
    3: "march",
    4: "april",
    5: "may",
    6: "june",
    7: "july",
    8: "august",
    9: "september",
    10: "october",
    11: "november",
    12: "december",
}

GENRE_PL = {
    "country": "country",
    "indie_alternative": "indie / alternative",
    "folk_blues": "folk / blues",
    "rock": "rock",
    "metal": "metal",
    "jazz": "jazz",
    "pop": "pop",
    "electronic": "elektroniczna",
    "funk_soul": "funk / soul",
    "hip_hop": "hip-hop",
    "r_and_b": "R&B",
    "classical": "klasyka",
    "latin": "latin",
    "reggae": "reggae",
    "punk": "punk",
}

CITIES: list[dict[str, Any]] = [
    {
        "id": "warszawa",
        "name": "Warszawa",
        "metros": [{"id": 31787, "slug": "poland-warsaw"}],
        "kupbilecik": [{"id": 3, "slug": "warszawa"}],
        "localities": {"warsaw": "Warszawa", "warszawa": "Warszawa"},
    },
    {
        "id": "krakow",
        "name": "Kraków",
        "metros": [{"id": 34786, "slug": "poland-krakow"}],
        "kupbilecik": [{"id": 2, "slug": "krakow"}],
        "localities": {
            "krakow": "Kraków",
            "kraków": "Kraków",
            "cracow": "Kraków",
        },
    },
    {
        "id": "wroclaw",
        "name": "Wrocław",
        "metros": [{"id": 53772, "slug": "poland-wroclaw"}],
        "kupbilecik": [{"id": 78, "slug": "wroclaw"}],
        "localities": {"wroclaw": "Wrocław", "wrocław": "Wrocław"},
    },
    {
        "id": "lodz",
        "name": "Łódź",
        "metros": [{"id": 54715, "slug": "poland-lodz"}],
        "kupbilecik": [{"id": 9, "slug": "lodz"}],
        "localities": {"lodz": "Łódź", "łódź": "Łódź"},
    },
    {
        "id": "poznan",
        "name": "Poznań",
        "metros": [{"id": 31765, "slug": "poland-poznan"}],
        "kupbilecik": [{"id": 27, "slug": "poznan"}],
        "localities": {"poznan": "Poznań", "poznań": "Poznań"},
    },
    {
        "id": "trojmiasto",
        "name": "Trójmiasto",
        "metros": [
            {"id": 31736, "slug": "poland-gdansk"},
            {"id": 31737, "slug": "poland-gdynia"},
        ],
        "kupbilecik": [
            {"id": 55, "slug": "gdansk"},
            {"id": 113, "slug": "gdynia"},
            {"id": 64, "slug": "sopot"},
        ],
        "localities": {
            "gdansk": "Gdańsk",
            "gdańsk": "Gdańsk",
            "gdynia": "Gdynia",
            "sopot": "Sopot",
        },
    },
    {
        "id": "katowice",
        "name": "Katowice",
        "metros": [{"id": 31745, "slug": "poland-katowice"}],
        "kupbilecik": [{"id": 61, "slug": "katowice"}],
        "localities": {"katowice": "Katowice"},
    },
    {
        "id": "szczecin",
        "name": "Szczecin",
        "metros": [{"id": 31779, "slug": "poland-szczecin"}],
        "kupbilecik": [{"id": 10, "slug": "szczecin"}],
        "localities": {"szczecin": "Szczecin"},
    },
]

CSV_FIELDS = [
    "date",
    "time",
    "artist",
    "venue",
    "city",
    "city_id",
    "source",
    "url",
    "genre",
]

VENUE_STOPWORDS = {
    "klub",
    "club",
    "sala",
    "hall",
    "centrum",
    "concert",
    "koncertowa",
    "koncertowe",
    "muzyczny",
    "muzyczne",
    "muzyczna",
    "arena",
    "hala",
}


def city_by_id(city_id: str) -> dict[str, Any]:
    for city in CITIES:
        if city["id"] == city_id:
            return city
    raise KeyError(city_id)


def add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, total % 12 + 1


def last_day_of_month(year: int, month: int) -> date:
    y, m = add_months(year, month, 1)
    return date(y, m, 1) - timedelta(days=1)


def window_end(today: date, months_ahead: int = MONTHS_AHEAD) -> date:
    y, m = add_months(today.year, today.month, months_ahead)
    return last_day_of_month(y, m)


def months_to_fetch(start: date, end: date) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        y, m = add_months(y, m, 1)
    return out


def metro_url(metro: dict[str, Any]) -> str:
    return f"https://www.songkick.com/metro-areas/{metro['id']}-{metro['slug']}"


def kupbilecik_concerts_url(
    city_id: int, page: int, start: date, end: date
) -> str:
    query = {
        "qc": str(city_id),
        "qcd": "1",
        "qds": start.isoformat(),
        "qde": end.isoformat(),
    }
    if page > 1:
        query["page"] = str(page)
    return "https://www.kupbilecik.pl/pl/concerts?" + urllib.parse.urlencode(query)


_last_request_at = 0.0


def fetch_url(url: str, timeout: int = 30) -> str:
    """Pobiera stronę z przerwą między żądaniami i krótkim ponowieniem."""
    global _last_request_at
    last_error: Exception | None = None
    for attempt in range(1, REQUEST_RETRIES + 1):
        wait = REQUEST_DELAY_SEC - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                _last_request_at = time.monotonic()
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            _last_request_at = time.monotonic()
            last_error = exc
            print(
                f"Ostrzeżenie: {url} próba {attempt}/{REQUEST_RETRIES} nieudana ({exc})",
                file=sys.stderr,
            )
            if attempt < REQUEST_RETRIES:
                time.sleep(1.5 * attempt)
    assert last_error is not None
    raise last_error


def parse_json_ld_blocks(page_html: str) -> list[Any]:
    blocks = re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        page_html,
        flags=re.I | re.S,
    )
    out: list[Any] = []
    for block in blocks:
        try:
            out.append(json.loads(block))
        except json.JSONDecodeError:
            continue
    return out


def _as_types(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if value is None:
        return []
    return [str(value)]


def extract_music_events(page_html: str) -> list[dict[str, Any]]:
    """Wydarzenia MusicEvent z JSON-LD, także zagnieżdżone w @graph / ItemList."""
    events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, list):
            for item in obj:
                walk(item)
            return
        if not isinstance(obj, dict):
            return
        types = _as_types(obj.get("@type"))
        if "MusicEvent" in types:
            key = str(obj.get("@id") or obj.get("url") or id(obj))
            if key not in seen_ids:
                seen_ids.add(key)
                events.append(obj)
        for value in obj.values():
            if isinstance(value, (dict, list)):
                walk(value)

    for data in parse_json_ld_blocks(page_html):
        walk(data)
    return events


def pagination_last_page(page_html: str) -> int:
    pages = [int(num) for num in re.findall(r"[?&]page=(\d+)", page_html)]
    return max(pages) if pages else 1


def clean_url(url: str | None) -> str:
    if not url:
        return ""
    url = url.split("?", 1)[0].strip()
    if url.startswith("http://"):
        url = "https://" + url[7:]
    return url


def parse_start(start: str | None) -> tuple[date | None, str | None]:
    if not start:
        return None, None
    start = start.strip()
    try:
        if "T" in start:
            dt = datetime.fromisoformat(start)
            return dt.date(), dt.strftime("%H:%M")
        return date.fromisoformat(start[:10]), None
    except ValueError:
        try:
            return date.fromisoformat(start[:10]), None
        except ValueError:
            return None, None


def venue_name(location: dict[str, Any] | None) -> str:
    if not location:
        return ""
    name = (location.get("name") or "").strip()
    locality = ""
    address = location.get("address") or {}
    if isinstance(address, dict):
        locality = (address.get("addressLocality") or "").strip()
    if name.lower() in {
        locality.lower(),
        "warsaw",
        "warszawa",
        "krakow",
        "wroclaw",
        "lodz",
        "poznan",
        "gdansk",
        "gdynia",
        "sopot",
        "katowice",
        "szczecin",
    }:
        return ""
    name = name.replace("Warszawa Powisle", "Warszawa Powiśle")
    return name


def locality_raw(location: dict[str, Any] | None) -> str:
    if not location:
        return ""
    address = location.get("address") or {}
    if isinstance(address, dict):
        return (address.get("addressLocality") or "").strip()
    return ""


def performer_list(event: dict[str, Any]) -> list[dict[str, Any]]:
    raw = event.get("performer") or []
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    return []


def artist_name(event: dict[str, Any]) -> str:
    raw_name = (event.get("name") or "").strip()
    title = raw_name.rsplit(" @ ", 1)[0].strip() if " @ " in raw_name else raw_name

    performers: list[str] = []
    seen: set[str] = set()
    for performer in performer_list(event):
        name = (performer.get("name") or "").strip()
        key = name.lower()
        if not name or key in PROMOTERS or key in seen:
            continue
        seen.add(key)
        performers.append(name)

    looks_like_event_title = bool(
        re.search(r"festival|\bfest\b|festivaland|\d{4}", title, flags=re.I)
    )
    if title and looks_like_event_title:
        first = performers[0].lower() if performers else ""
        if not first or title.lower() != first:
            return title

    if performers:
        return ", ".join(performers)
    return title or "Koncert"


def genres_of(event: dict[str, Any]) -> str | None:
    found: list[str] = []
    seen: set[str] = set()
    for performer in performer_list(event):
        for genre in performer.get("genre") or []:
            if not isinstance(genre, str):
                continue
            key = genre.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            found.append(GENRE_PL.get(key, key.replace("_", " ")))
    return ", ".join(found) if found else None


def is_excluded_venue(venue: str) -> bool:
    key = venue.lower()
    if key in EXCLUDED_VENUES:
        return True
    if "stand up" in key or "standup" in key:
        return True
    return False


def is_comedy_show(raw: dict[str, Any], artist: str) -> bool:
    """Pomija typowe występy stand-up / comedy, nie koncerty."""
    names: list[str] = []
    for performer in performer_list(raw):
        name = (performer.get("name") or "").strip()
        if name and name.lower() not in PROMOTERS:
            names.append(name)
    if names and all(
        "comedy" in name.lower() or name.lower() in {"red mic", "red mic comedy"}
        for name in names
    ):
        return True
    combined = f"{artist} {raw.get('name') or ''}".lower()
    if "comedy" in combined and "red mic" in combined:
        return True
    if re.search(r"\bstand[\s-]?up\b|\bkabaret\b", combined):
        return True
    return False


def attach_city_id(event: dict[str, Any], city_id: str) -> dict[str, Any]:
    out = dict(event)
    out["city_id"] = city_id
    return out


def normalize_event(
    raw: dict[str, Any], city_conf: dict[str, Any], source: str
) -> dict[str, Any] | None:
    location = raw.get("location") if isinstance(raw.get("location"), dict) else {}
    city_src = locality_raw(location)
    canonical = city_conf["localities"].get(city_src.lower())
    if not canonical:
        return None

    venue = venue_name(location)
    if is_excluded_venue(venue):
        return None

    event_date, event_time = parse_start(raw.get("startDate"))
    if event_date is None:
        return None

    url = clean_url(raw.get("url"))
    if not url:
        return None

    artist = artist_name(raw)
    if is_comedy_show(raw, artist):
        return None

    return {
        "date": event_date.isoformat(),
        "time": event_time,
        "artist": artist,
        "venue": venue,
        "city": canonical,
        "city_id": city_conf["id"],
        "source": source,
        "url": url,
        "genre": genres_of(raw),
    }


def filter_and_dedupe(
    raw_events: list[dict[str, Any]],
    city_conf: dict[str, Any],
    start: date,
    end: date,
    source: str,
) -> tuple[list[dict[str, Any]], int]:
    """Zwraca (wydarzenia, liczba odrzuconych spoza miasta)."""
    by_url: dict[str, dict[str, Any]] = {}
    rejected_outside = 0
    for raw in raw_events:
        location = raw.get("location") if isinstance(raw.get("location"), dict) else {}
        city_src = locality_raw(location)
        if city_src and city_src.lower() not in city_conf["localities"]:
            rejected_outside += 1
            continue
        event = normalize_event(raw, city_conf, source)
        if not event:
            continue
        event_date = date.fromisoformat(event["date"])
        if event_date < start or event_date > end:
            continue
        by_url[event["url"]] = event

    events = list(by_url.values())
    events.sort(key=lambda e: (e["date"], e["time"] or "99:99", e["artist"].lower()))
    return events, rejected_outside


def fetch_songkick_city(
    city_conf: dict[str, Any], start: date, end: date
) -> tuple[list[dict[str, Any]], list[str], int]:
    notes: list[str] = []
    collected: list[dict[str, Any]] = []
    failures = 0
    month_count = 0
    for metro in city_conf["metros"]:
        base = metro_url(metro)
        for year, month in months_to_fetch(start, end):
            month_count += 1
            slug = f"{MONTH_SLUG[month]}-{year}"
            url = f"{base}/{slug}"
            try:
                page = fetch_url(url)
            except Exception as exc:  # noqa: BLE001
                failures += 1
                notes.append(f"Songkick {metro['slug']}/{slug}: błąd ({exc})")
                print(f"Ostrzeżenie: nie udało się pobrać {url} ({exc})", file=sys.stderr)
                continue
            raw_events = extract_music_events(page)
            notes.append(
                f"Songkick {metro['slug']}/{slug}: {len(raw_events)} wydarzeń w JSON-LD"
            )
            collected.extend(raw_events)
    if failures and failures == month_count:
        raise RuntimeError(
            f"Nie udało się pobrać żadnej strony Songkick dla {city_conf['name']}"
        )
    events, rejected = filter_and_dedupe(
        collected, city_conf, start, end, "Songkick"
    )
    if rejected:
        notes.append(f"Songkick: odrzucono {rejected} wydarzeń spoza {city_conf['name']}")
    if failures:
        notes.append(
            f"Songkick, częściowy pobór: nie udało się {failures} z {month_count} stron miesięcznych"
        )
    return events, notes, failures


def fetch_kupbilecik_city(
    city_conf: dict[str, Any], start: date, end: date
) -> tuple[list[dict[str, Any]], list[str], int]:
    notes: list[str] = []
    collected: list[dict[str, Any]] = []
    failures = 0
    page_count = 0
    sources = city_conf.get("kupbilecik") or []
    if not sources:
        return [], ["KupBilecik: brak identyfikatora miasta"], 0

    for place in sources:
        first_url = kupbilecik_concerts_url(place["id"], 1, start, end)
        try:
            first_page = fetch_url(first_url)
        except Exception as exc:  # noqa: BLE001
            failures += 1
            page_count += 1
            notes.append(f"KupBilecik {place['slug']}: błąd strony 1 ({exc})")
            print(f"Ostrzeżenie: nie udało się pobrać {first_url} ({exc})", file=sys.stderr)
            continue

        last_page = min(pagination_last_page(first_page), KUPBILECIK_MAX_PAGES)
        raw_first = extract_music_events(first_page)
        notes.append(
            f"KupBilecik {place['slug']}: {len(raw_first)} wydarzeń na stronie 1/{last_page}"
        )
        collected.extend(raw_first)
        page_count += 1

        for page_no in range(2, last_page + 1):
            url = kupbilecik_concerts_url(place["id"], page_no, start, end)
            try:
                page = fetch_url(url)
            except Exception as exc:  # noqa: BLE001
                failures += 1
                page_count += 1
                notes.append(
                    f"KupBilecik {place['slug']}: błąd strony {page_no} ({exc})"
                )
                print(f"Ostrzeżenie: nie udało się pobrać {url} ({exc})", file=sys.stderr)
                continue
            raw_events = extract_music_events(page)
            page_count += 1
            if not raw_events:
                notes.append(
                    f"KupBilecik {place['slug']}: strona {page_no} bez wydarzeń, przerywam"
                )
                break
            collected.extend(raw_events)

    if sources and failures and failures == page_count:
        raise RuntimeError(
            f"Nie udało się pobrać żadnej strony KupBilecik dla {city_conf['name']}"
        )

    events, rejected = filter_and_dedupe(
        collected, city_conf, start, end, "KupBilecik"
    )
    notes.append(f"KupBilecik: {len(events)} koncertów po filtrze miasta")
    if rejected:
        notes.append(
            f"KupBilecik: odrzucono {rejected} wydarzeń spoza {city_conf['name']}"
        )
    if failures:
        notes.append(
            f"KupBilecik, częściowy pobór: nie udało się {failures} z {page_count} stron"
        )
    return events, notes, failures


def fold_text(value: str) -> str:
    text = unicodedata.normalize("NFD", value or "")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def artist_fold(name: str) -> str:
    text = fold_text(name)
    text = re.split(r"\b(?:tour|trasa)\b", text, maxsplit=1)[0].strip()
    return text


def venue_fold(name: str) -> str:
    tokens = [
        token
        for token in fold_text(name).split()
        if token not in VENUE_STOPWORDS
    ]
    return " ".join(tokens)


def similar_text(left: str, right: str) -> bool:
    if not left or not right:
        return left == right
    if left == right:
        return True
    if left in right or right in left:
        return True
    left_tokens = set(left.split())
    right_tokens = set(right.split())
    if not left_tokens or not right_tokens:
        return False
    return left_tokens <= right_tokens or right_tokens <= left_tokens


def is_duplicate(event: dict[str, Any], other: dict[str, Any]) -> bool:
    if event.get("date") != other.get("date"):
        return False
    return similar_text(
        artist_fold(event.get("artist") or ""),
        artist_fold(other.get("artist") or ""),
    ) and similar_text(
        venue_fold(event.get("venue") or ""),
        venue_fold(other.get("venue") or ""),
    )


def merge_events(
    primary: list[dict[str, Any]], secondary: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    """Dokłada wydarzenia z drugiego źródła, jeśli nie powtarzają tych z pierwszego."""
    kept = list(primary)
    by_date: dict[str, list[dict[str, Any]]] = {}
    seen_urls: set[str] = set()
    for event in kept:
        by_date.setdefault(event["date"], []).append(event)
        if event.get("url"):
            seen_urls.add(event["url"])

    duplicates = 0
    for event in secondary:
        url = event.get("url") or ""
        if url and url in seen_urls:
            duplicates += 1
            continue
        candidates = by_date.get(event["date"], [])
        if any(is_duplicate(event, other) for other in candidates):
            duplicates += 1
            continue
        kept.append(event)
        by_date.setdefault(event["date"], []).append(event)
        if url:
            seen_urls.add(url)

    kept.sort(
        key=lambda e: (e["date"], e["time"] or "99:99", e["city"], e["artist"].lower())
    )
    return kept, duplicates


def events_from_source(
    events: list[dict[str, Any]], source: str
) -> list[dict[str, Any]]:
    return [event for event in events if (event.get("source") or "") == source]


def drop_past_and_future(
    events: list[dict[str, Any]], start: date, end: date
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for event in events:
        if not isinstance(event, dict):
            continue
        raw_date = event.get("date") or ""
        try:
            event_date = date.fromisoformat(str(raw_date)[:10])
        except ValueError:
            continue
        if event_date < start or event_date > end:
            continue
        url = event.get("url") or ""
        if url in seen:
            continue
        if url:
            seen.add(url)
        out.append(event)
    out.sort(key=lambda e: (e.get("date") or "", e.get("time") or "99:99", (e.get("artist") or "").lower()))
    return out


def load_previous() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    if not JSON_PATH.exists():
        return [], {}
    try:
        data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Nie można odczytać poprzedniego {JSON_PATH.name} ({exc})", file=sys.stderr)
        return [], {}
    events = data.get("events") or []
    if not isinstance(events, list):
        events = []
    meta: dict[str, dict[str, Any]] = {}
    for item in data.get("cities") or []:
        if isinstance(item, dict) and item.get("id"):
            meta[str(item["id"])] = item
    if not meta and events:
        meta["warszawa"] = {
            "id": "warszawa",
            "name": "Warszawa",
            "updated_at": data.get("updated_at"),
            "count": data.get("count"),
            "notes": data.get("notes") or [],
            "stale": False,
        }
    return events, meta


def previous_events_for_city(
    previous_events: list[dict[str, Any]],
    city_conf: dict[str, Any],
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    accepted = set(city_conf["localities"].values())
    accepted_keys = set(city_conf["localities"].keys())
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for event in previous_events:
        if not isinstance(event, dict):
            continue
        event_city_id = (event.get("city_id") or "").strip()
        city = (event.get("city") or "").strip()
        if event_city_id:
            if event_city_id != city_conf["id"]:
                continue
        elif city not in accepted and city.lower() not in accepted_keys:
            continue
        url = event.get("url") or ""
        if url in seen:
            continue
        if url:
            seen.add(url)
        out.append(attach_city_id(event, city_conf["id"]))
    return drop_past_and_future(out, start, end)


def write_csv(events: list[dict[str, Any]]) -> None:
    with CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for event in events:
            row = {field: event.get(field) if event.get(field) is not None else "" for field in CSV_FIELDS}
            writer.writerow(row)


def source_counts(events: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for event in events:
        source = event.get("source") or "nieznane"
        counts[source] = counts.get(source, 0) + 1
    return counts


def fetch_source_or_previous(
    label: str,
    fetcher,
    city: dict[str, Any],
    start: date,
    end: date,
    previous_for_city: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str], bool, bool, str | None]:
    """Zwraca (wydarzenia, notatki, sukces, dane_z_poprzedniego_biegu, błąd)."""
    try:
        events, notes, failures = fetcher(city, start, end)
        return events, notes, True, False, None
    except Exception as exc:  # noqa: BLE001
        old = events_from_source(previous_for_city, label)
        note = f"{label}: odświeżenie nieudane ({exc})"
        if old:
            note += f", zostawiam {len(old)} wydarzeń z poprzedniej listy"
        print(
            f"Ostrzeżenie: nie udało się odświeżyć {label} dla {city['name']} ({exc}). "
            f"Zostawiam poprzednią listę ({len(old)} wydarzeń).",
            file=sys.stderr,
        )
        return old, [note], False, bool(old), str(exc)


def main() -> int:
    generated = datetime.now(TZ)
    start = generated.date()
    end = window_end(start, MONTHS_AHEAD)
    previous_events, previous_meta = load_previous()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Pobieram koncerty: {start.isoformat()} – {end.isoformat()}")

    by_city: dict[str, list[dict[str, Any]]] = {}
    city_meta: dict[str, dict[str, Any]] = {}
    any_success = False
    sources_ok: set[str] = set()
    total_duplicates = 0

    for city in CITIES:
        cid = city["id"]
        print(f"\n=== {city['name']} ===")
        previous_for_city = previous_events_for_city(
            previous_events, city, start, end
        )

        songkick_events, songkick_notes, songkick_ok, songkick_stale, songkick_error = (
            fetch_source_or_previous(
                "Songkick", fetch_songkick_city, city, start, end, previous_for_city
            )
        )
        kup_events, kup_notes, kup_ok, kup_stale, kup_error = fetch_source_or_previous(
            "KupBilecik", fetch_kupbilecik_city, city, start, end, previous_for_city
        )

        if songkick_ok:
            sources_ok.add("Songkick")
        if kup_ok:
            sources_ok.add("KupBilecik")
        if songkick_ok or kup_ok:
            any_success = True

        events, duplicates = merge_events(songkick_events, kup_events)
        total_duplicates += duplicates
        by_city[cid] = events

        notes = list(songkick_notes) + list(kup_notes)
        if duplicates:
            notes.append(
                f"Połączono źródła: pominięto {duplicates} powtórzeń z KupBilecik"
            )
        counts = source_counts(events)
        stale = (not songkick_ok or songkick_stale) and (not kup_ok or kup_stale)
        if not songkick_ok and not kup_ok:
            stale = True
        errors = [err for err in (songkick_error, kup_error) if err]
        prev = previous_meta.get(cid) or {}
        city_meta[cid] = {
            "id": cid,
            "name": city["name"],
            "metro_ids": [m["id"] for m in city["metros"]],
            "source_metros": [metro_url(m) for m in city["metros"]],
            "kupbilecik_ids": [p["id"] for p in city.get("kupbilecik") or []],
            "updated_at": generated.isoformat(timespec="seconds")
            if (songkick_ok or kup_ok)
            else prev.get("updated_at"),
            "ok": bool(songkick_ok or kup_ok),
            "stale": stale,
            "error": "; ".join(errors) if errors else None,
            "count": len(events),
            "counts_by_source": counts,
            "duplicates_removed": duplicates,
            "date_from": events[0]["date"] if events else None,
            "date_to": events[-1]["date"] if events else None,
            "partial": (not songkick_ok) or (not kup_ok),
            "notes": notes,
        }
        print(
            f"Zapisano {len(events)} koncertów dla {city['name']} "
            f"(Songkick {counts.get('Songkick', 0)}, "
            f"KupBilecik {counts.get('KupBilecik', 0)}, "
            f"powtórzenia {duplicates})"
        )
        if events:
            print(f"  zakres: {events[0]['date']} – {events[-1]['date']}")
        for note in notes:
            print(f"  {note}")

    if not any_success and not previous_events:
        print("Nie udało się pobrać danych dla żadnego miasta.", file=sys.stderr)
        return 1

    all_events: list[dict[str, Any]] = []
    for city in CITIES:
        all_events.extend(by_city[city["id"]])
    all_events.sort(
        key=lambda e: (e["date"], e["time"] or "99:99", e["city"], e["artist"].lower())
    )

    sources_used = [
        name for name in ("Songkick", "KupBilecik") if name in sources_ok
    ]
    if not sources_used:
        sources_used = ["Songkick", "KupBilecik"]

    payload = {
        "updated_at": generated.isoformat(timespec="seconds"),
        "timezone": "Europe/Warsaw",
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "sources_used": sources_used,
        "duplicates_removed": total_duplicates,
        "count": len(all_events),
        "counts_by_source": source_counts(all_events),
        "cities": [city_meta[c["id"]] for c in CITIES],
        "events": all_events,
    }
    JSON_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    write_csv(all_events)

    print(f"\nRazem {len(all_events)} koncertów")
    print(f"Źródła: {', '.join(sources_used)}")
    print(f"Powtórzenia między źródłami: {total_duplicates}")
    print(f"JSON: {JSON_PATH}")
    print(f"CSV: {CSV_PATH}")
    for city in CITIES:
        meta = city_meta[city["id"]]
        flag = " (poprzednia lista)" if meta.get("stale") else ""
        rng = ""
        if meta.get("date_from"):
            rng = f", {meta['date_from']} – {meta['date_to']}"
        counts = meta.get("counts_by_source") or {}
        by_src = ", ".join(
            f"{name} {counts[name]}" for name in ("Songkick", "KupBilecik") if name in counts
        )
        print(f"  {city['name']}: {meta['count']} ({by_src or 'brak'}){rng}{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
