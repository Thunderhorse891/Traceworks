"""Worldwide public property research. Directory links never count as retrieved records."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urlencode

import research as r
import sales
import metro
from vendor import openlocationcode as olc

COUNTRIES = json.loads((r.HERE / "vendor/countries.min.json").read_text(encoding="utf-8"))
STATES = json.loads((r.HERE / "states.json").read_text(encoding="utf-8"))
WORLD = json.loads((r.HERE / "registries.json").read_text(encoding="utf-8"))
PROPERTY = re.compile(
    r"\b(?:property|parcels?|deeds?|land (?:registry|records?|title|register)|lots? (?:#|no\.?|number|\d+)|cadast\w+|real estate|appraisals?|assessor|title search|mortgages?|liens?|plot number|tax map|plus code|map|address search|who owns|property owner|owner search|properties)\b",
    re.I,
)
ADDRESS = re.compile(
    r"\b\d+(?:-\d+)?[A-Za-z]?\s+(?:[\w.'’-]+\s+){0,6}(?:st|street|rd|road|ave|avenue|platz|platzstraße|blvd|boulevard|way|drive|dr|ln|lane|square|sq|court|ct|pkwy|parkway|hwy|highway|terrace|pl|place|circle|trail)\b",
    re.I,
)
BLOCK = re.compile(
    r"@|https?://|[<>;{}]|\b(?:SSN|DOB|secret|patient|client|confidential|password|retainer|attorney|phone|e-?mail|private|token|credentials?|my case|spouse|husband|wife|he lives|she lives)\b",
    re.I,
)
CODE = re.compile(r"(?<![\w+])[23456789CFGHJMPQRVWX0]{8}\+[23456789CFGHJMPQRVWX]{2,7}(?!\w)", re.I)
COUNTY = re.compile(r"\b(Travis|Williamson|Dallas|Tarrant|Harris)\s+County\b", re.I)


def aliases():
    lookup = {}
    for code, row in COUNTRIES.items():
        for key in (row["name"], row["native"], *row.get("alias", [])):
            if len(key) > 2 and key.lower() not in {"america", "congo"}:
                lookup[r.normal(key)] = code
    lookup.update({"uk": "GB", "u.k.": "GB", "u.s.": "US", "u.s.a.": "US", "usa": "US"})
    return lookup


NAMES = aliases()
COUNTRY_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(s) for s in sorted(NAMES, key=len, reverse=True)) + r")(?!\w)"
)


def country(text):
    low = re.sub(r"\b(?:new mexico|new jersey|rhode island)\b", " ", r.normal(text))
    hits = COUNTRY_RE.findall(low)
    if hits:
        return NAMES[hits[-1]]
    if re.search(r"\bUS\b", text):
        return "US"
    return ""


def single(entry):
    return dict(title=entry["name"], url=entry["url"], text=entry["note"])


def _matches(items, text):
    """Prefer the last specified region and the longest overlapping alias."""
    found = []
    low = r.normal(text)
    general = {"uk", "u.k.", "united kingdom", "canada", "canadian", "india", "australia", "australian"}
    for entry in items:
        scores = []
        for alias in entry["aliases"]:
            word = r.normal(alias)
            if len(word) < 3:
                pattern = r"(?<!\w)" + re.escape(word.upper()) + r'(?=\s*\d{5}\b|\s*[,?.!"]|$)'
                matches = re.finditer(pattern, text)
            else:
                pattern = r"(?<!\w)" + re.escape(word) + r"(?!\w)"
                matches = re.finditer(pattern, low)
            for hit in matches:
                scores.append((word not in general, hit.end(), len(word)))
        if scores:
            found.append((max(scores), entry))
    return [entry for _, entry in sorted(found, key=lambda pair: pair[0], reverse=True)]


def region(text):
    code = country(text)
    # Exclude a US street name from the jurisdiction when there is a city/state suffix.
    context = re.sub(r"^.*?\d+[A-Za-z]?\s+[^,]+,\s*(?=\S)", "", text)
    if context != text:
        code = country(context)
    states = _matches(STATES, context)
    regional = [s for s in states if "usa" not in s["aliases"]]
    if code == "GE" and re.search(
        r"\b(?:county|atlanta|savannah|usa|united states|state of georgia)\b", text, re.I
    ):
        code = "US"
    if (
        code == "GE"
        and "georgia" in text.casefold()
        and not re.search(r"\b(?:country|tbilisi|republic|batumi)\b", text, re.I)
    ):
        return "ambiguous", []
    if code and code != "US":
        hits = _matches(WORLD, context)
        if not hits:
            hits = _matches(WORLD, COUNTRIES[code]["name"])
        return code, hits[:1]
    if regional:
        return "US", regional[:1]
    if code == "US":
        return code, states or [STATES[-1]]
    return code, _matches(WORLD, context)[:1]


CATALOG = json.loads((r.HERE / "vendor/openaddresses.json").read_text(encoding="utf-8"))


def parcel_website(text, code, matches):
    """Match only fixed metadata. Never contact or download a GIS dataset automatically."""
    if code == "US" and matches:
        abbr = next((x.upper() for x in matches[0]["aliases"] if len(x) == 2 and x != "us"), None)
        if not abbr:
            return None
        prefix = "US-" + abbr + "/"
        area = r.normal(text).replace("’", "'")
        places = sorted(
            (k[len(prefix) :] for k in CATALOG if k.startswith(prefix) and not k.endswith("*")),
            key=len,
            reverse=True,
        )
        place = next(
            (
                name
                for name in places
                if re.search(r"(?<!\w)" + re.escape(name) + r"\s+(?:county|borough|parish)\b", area)
            ),
            "*",
        )
        url = CATALOG.get(prefix + place)
        label = abbr if place == "*" else place.title() + ", " + abbr
    else:
        url = CATALOG.get(code)
        label = COUNTRIES[code]["name"] if url else ""
    if url and r.public_url(url):
        return dict(
            title=f"Parcel data · {label} (OpenAddresses)",
            url=url,
            text="Catalog link only. Check the publisher, coverage, date and reuse terms.",
        )


def registry(text):
    code, matches = region(text)
    if code == "ambiguous":
        return (
            "Do you mean the US state of Georgia or the country of Georgia? Include the city or county.",
            [],
        )
    extra = parcel_website(text, code, matches)
    tx = bool(re.search(r"\b(?:tx|texas)\b", text, re.I)) and code in ("", "US")
    county = COUNTY.search(text)
    if tx and county:
        preferred = [
            p
            for p in r.PORTALS
            if p["category"] == "Property" and county[1].casefold() in p["name"].casefold()
        ]
        if preferred and not (
            county[1].lower() == "williamson" and re.search(r"\b(?:deed|lien|title)", text, re.I)
        ):
            matches = preferred + matches
    matched = []
    for item in matches:
        if r.public_url(item["url"]) and item["url"] not in [x["url"] for x in matched]:
            matched.append(single(item))
    if matched:
        first = matched[0]
        if extra and all(x["url"] != extra["url"] for x in matched):
            matched.insert(1, extra)
        return (
            f"Start with {first['title']}. {first['text']} I haven’t verified an individual title.",
            matched[:3],
        )
    if code:
        name = COUNTRIES[code]["name"]
        link = "https://www.google.com/search?" + urlencode(
            {"q": name + " official land registry cadastral records"}
        )
        return (
            f"I recognize {name}, but I don’t have a verified title index for that area. "
            "The link searches for the registry only. Check the issuing authority before relying on any record.",
            [dict(title=f"Find the land registry for {name}", url=link, text="Manual web search")]
            + ([extra] if extra else []),
        )
    return (
        "Which country and state, province or county should I check? For example, “Deed records in Fulton County, Georgia, USA.”",
        [],
    )


@dataclass(frozen=True)
class Request:
    question: str
    query: str = ""
    mode: str = "Property"
    sources: tuple = ()
    local: bool = True
    county: str = ""
    kind: str = "guide"


def plan(text):
    s = " ".join(text.split()).strip().rstrip("?!").replace("“", '"').replace("”", '"')
    if re.search(r"\b(?:sales?|sold|house prices?|prices? paid|transactions?)\b", s, re.I):
        postcode = sales.match(s)
        if postcode and not re.search(r"\b(?:Scotland|Northern Ireland)\b", s, re.I):
            return Request(s, postcode, sources=("sales",), local=False, kind="sales")
    if not PROPERTY.search(s) and not ADDRESS.search(s) and not CODE.search(s):
        return None
    if not s or len(s) > 500:
        raise ValueError("Use one short query at a time.")
    full = CODE.search(s)
    if full and olc.isFull(full[0].upper()):
        return Request(s, full[0].upper(), kind="plus")
    if re.search(
        r"\b(?:where (?:can|do|should)|how (?:can|do)|which (?:portal|office)|owned by|owner search)\b",
        s,
        re.I,
    ):
        return Request(s)
    if s.count('"') not in (0, 2):
        raise ValueError("Put just the address or place between a pair of double quotes.")
    quoted = re.search(r'"([^"]+)"', s)
    raw = quoted[1] if quoted else s
    if BLOCK.search(raw):
        raise ValueError("Use only a public property address or parcel ID with its jurisdiction.")
    code, state = region(s)
    if re.search(r"\bwho owns\b", s, re.I) and not re.search(
        r"\d|\b(?:parcel|property|land|building|plot)\b", s, re.I
    ):
        raise ValueError(
            "For a property, include its address and jurisdiction. For an organization, ask “Find companies called …” to check the entity index."
        )
    if code == "ambiguous":
        return Request(s)
    county = COUNTY.search(s)
    tx = bool(re.search(r"\b(tx|texas)\b", s, re.I)) and code in ("US", "")
    county = county[1].title() if county and tx else ""
    identification = re.search(
        r'\b(?:parcel|property|account|prop)\s*(?:id|number|no\.?|#)\s*[:#]?\s*"?((?=[A-Z0-9-]*\d)[0-9A-Z-]{2,28})\b',
        s,
        re.I,
    )
    if identification:
        if not county or not _serves(county):
            return Request(s, kind="id-guide")
        return Request(s, identification[1], sources=("parcel",), local=False, county=county, kind="id")
    if not quoted:
        start = re.search(r"(?<!\w)\d{1,7}(?:-\d{1,5})?[a-z]?\s+[\w\u00c0-\uffff]", s, re.I)
        if start and (ADDRESS.search(s) or re.search(r"\b(?:map|address|property|owns)\b", s, re.I)):
            raw = s[start.start() :]
        elif re.fullmatch(r"map\s+.+", s, re.I):
            raw = s.split(" ", 1)[1]
        else:
            return Request(s)
    elif not (re.search(r"\d", raw) or re.search(r"\b(?:map|address)\b", s, re.I)):
        return Request(s)
    raw = raw.strip(" ,.")
    if not 3 <= len(raw) <= 135 or len(raw.split()) > 19 or not re.fullmatch(r"[\w\s.,/'’#()–-]+", raw):
        raise ValueError("Put only the address in double quotes. Include the city and country.")
    if re.search(
        r"\b(?:please|show|find|search|whose|explain|history|report|bought|owns|owned|owner|look|send|give|tell|what|and|records?|called|previously|worth)\b",
        raw,
        re.I,
    ):
        raise ValueError(
            "Separate the public address with double quotes, leaving your question outside."
        )
    if len(raw.split()) < 2 and not re.search(r"\bmap\b", s, re.I):
        return Request(s)
    if county and _serves(county):
        street = re.split(r"\s+(?:in\s+)?(?:Travis|Williamson)\s+County\b", raw, flags=re.I)[0].strip(
            " ,"
        )
        return Request(s, street, sources=("parcel",), local=False, county=county, kind="address")
    if (
        not code
        and not state
        and "," not in raw
        and not metro.match(s)
        and not re.search(r"\bmap\b", s, re.I)
    ):
        raise ValueError("Include the city and country so I can distinguish similar addresses.")
    if quoted and not metro.match(raw) and metro.match(s):
        suffix = s[quoted.end() :].strip(" ,")
        if re.fullmatch(
            r"(?i)(?:in )?(?:(?:manhattan|queens|staten island|brooklyn|bronx|new york)[ ,]+)?(?:ny|nyc|new york(?: city)?)(?:[ ,]+\d{5})?",
            suffix,
        ):
            raw += ", " + re.sub(r"^in ", "", suffix, flags=re.I)
    if re.match(r"^\d", raw) and metro.match(raw):
        return Request(s, raw, sources=("metro",), local=False, kind="metro")
    if quoted and not region(raw)[0] and code:
        raw = raw + ", " + COUNTRIES[code]["name"]
    if code == "US" and re.match(r"^\d", raw):
        return Request(s, raw, sources=("census",), local=False, kind="us")
    return Request(s, raw, sources=("photon",), local=False, kind="world")


def _serves(county):
    import parcels

    return parcels.available(county)


def _map(lat, lon):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Invalid map result")
    return dict(
        title="OpenStreetMap · © OpenStreetMap contributors",
        url=f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=17/{lat:.6f}/{lon:.6f}",
        text="Map location only. No boundary or title information.",
    )


def _read(p):
    if p.kind == "us":
        url = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress?" + urlencode(
            dict(
                address=p.query, benchmark="Public_AR_Current", vintage="Current_Current", format="json"
            )
        )
        data = json.loads(r.fetch(url, {}))["result"]["addressMatches"]
        candidates = []
        for row in data[:3]:
            area = row["geographies"].get("Counties", [])
            county = area[0].get("NAME", "") if area else ""
            label = row["matchedAddress"]
            if county:
                label += " · " + county
            candidates.append((label, row["coordinates"]["y"], row["coordinates"]["x"]))
        ref = dict(title="US Census Geocoder", url=url, text="Interpolated address match")
        return candidates, ref
    url = "https://photon.komoot.io/api/?" + urlencode({"q": p.query, "limit": 3, "lang": "en"})
    features = json.loads(r.fetch(url, {}))["features"]
    matches = []
    target = region(p.question)[0]
    primary = r.normal(p.query.split(",")[0]).strip(" .")
    exact = []
    suffixes = {
        "st": "street",
        "rd": "road",
        "ave": "avenue",
        "dr": "drive",
        "ln": "lane",
        "blvd": "boulevard",
    }

    def street_name(street):
        words = r.normal(street).strip(" .").split()
        if not words:
            return ""
        words[-1] = suffixes.get(words[-1], words[-1])
        return " ".join(words)

    for item in features[:3]:
        info = item["properties"]
        if target and info.get("countrycode", "").upper() != target:
            continue
        num = re.match(r"^(\d+[a-z]?)\b", p.query, re.I)
        if num and str(info.get("housenumber", "")).casefold() != num[1].casefold():
            continue
        street = str(info.get("street", ""))
        if (
            num
            and "," in p.query
            and street
            and street_name(primary[num.end() :]) != street_name(street)
        ):
            continue
        label = ", ".join(
            dict.fromkeys(
                str(info[k])
                for k in ("name", "housenumber", "street", "city", "state", "country")
                if info.get(k)
            )
        )
        if not label:
            continue
        lon, lat = item["geometry"]["coordinates"][:2]
        candidate = (label, lat, lon)
        if candidate not in matches:
            matches.append(candidate)
            if primary == r.normal(str(info.get("name", ""))):
                exact.append(candidate)
    return exact or matches, dict(
        title="Photon · OpenStreetMap search",
        url=url,
        text="Address candidates from komoot's search service",
    )


def answer(p):
    guide, links = registry(p.question)
    if p.kind == "guide":
        return guide, links
    if p.kind == "id-guide":
        return "I don’t have a direct parcel-ID feed for that jurisdiction. " + guide, links
    if p.kind == "plus":
        code = olc.decode(p.query)
        return (
            f"{p.query} marks a location near {code.latitudeCenter:.5f}, {code.longitudeCenter:.5f}. "
            "I decoded it locally. A Plus Code cannot establish title.",
            [_map(code.latitudeCenter, code.longitudeCenter)] + links[:2],
        )
    if p.kind == "sales":
        result = sales.lookup(p.query)
        rows = [x for x in result.rows if r.public_url(x["url"])]
        if not rows:
            description = (
                "No matching sales were returned."
                if result.status == r.STATUS["NOT_FOUND"]
                else "I couldn’t verify a sale from the price index."
            )
            return description + " Check the England and Wales price index.", [
                dict(
                    title="HM Land Registry · Price Paid Data",
                    url="https://landregistry.data.gov.uk/app/ppd/",
                    text="Public sale prices",
                )
            ]
        excerpt = "\n".join(f"{x['date']}   {x['title']}   {x['text']}" for x in rows[:3])
        caveat = " The results are incomplete." if result.status == r.STATUS["PARTIAL"] else ""
        refs = [dict(x, title=x["date"] + " · " + x["title"]) for x in rows[:3]]
        return (
            f"Recent reported sales for {p.query} (postcode area)\n{excerpt}\n"
            "These prices may refer to different properties." + caveat + "\n" + sales.ATTRIBUTION,
            refs,
        )
    if p.sources in (("parcel",), ("metro",)):
        import parcels

        result = (
            metro.lookup(p.query) if p.kind == "metro" else parcels.lookup(p.county, p.kind, p.query)
        )
        where = "New York City" if p.kind == "metro" else p.county + " County"
        rows = [item for item in result.rows if r.public_url(item["url"])]
        if rows:
            lead = rows[0]
            if len(rows) > 1 or result.status == r.STATUS["PARTIAL"]:
                return (
                    f"Multiple or incomplete parcel results in {where}. Confirm the parcel ID before relying on an owner name. "
                    + " · ".join(x["title"] for x in rows[:3]),
                    rows[:3] + links[:1],
                )
            return (
                f"{lead['title']}\n{lead['text']}\nCheck the recorded deed for current title.",
                [lead] + links[:2],
            )
        prefix = (
            "No matching parcel was returned."
            if result.status == r.STATUS["NOT_FOUND"]
            else "The parcel index did not provide a usable record."
        )
        return prefix + " " + guide, links
    try:
        matches, source = _read(p)
        if not matches:
            return "No clear address match. " + guide, links
        title, lat, lon = matches[0]
        link = _map(float(lat), float(lon))
        code = olc.encode(float(lat), float(lon))
        name = "US Census" if p.kind == "us" else "OpenStreetMap"
        if len(matches) > 1:
            return (
                f"{name} returned several possibilities. Please include a postcode or more detail. Candidates include "
                + " and ".join(x[0][:120] for x in matches[:2])
                + ". No owner was verified.",
                [source] + links[:2],
            )
        words = " ".join(str(title).split())[:190]
        if not links or p.kind == "us":
            # The federal geocoder often supplies a county missing from the question.
            _, more = registry(words)
            if more:
                links = more
        tail = f" For records, start with {links[0]['title']}." if links else ""
        return (
            f"{name} map candidate · {words}\nPlus Code {code}. Ownership and boundaries remain unverified."
            + tail,
            [source, link] + links[:2],
        )
    except Exception:
        return "I couldn’t verify a map match. " + guide, links
