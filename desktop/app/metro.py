"""NYC Department of City Planning PLUTO, tax-lot records by exact street address.

Public dataset and field definitions: https://data.cityofnewyork.us/d/64uk-42ks
Socrata equality parameters keep the street separate from query expressions.
"""

from __future__ import annotations

import hashlib
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode

import research as r


_ENDPOINT = "https://data.cityofnewyork.us/resource/64uk-42ks.json?"
_FIELDS = "address,borough,bbl,zipcode,ownername,lotarea,assesstot,yearbuilt,zonedist1,version"
_BOROS = {"MN": "Manhattan", "BX": "Bronx", "BK": "Brooklyn", "QN": "Queens", "SI": "Staten Island"}
_BBL_PREFIX = {"MN": "1", "BX": "2", "BK": "3", "QN": "4", "SI": "5"}
_CODES = {name.upper(): code for code, name in _BOROS.items()}
_CODES["NEW YORK"] = "MN"
_SUFFIX = re.compile(
    r"(?:^|[ ,]+)(?:IN )?(?:"
    r"(?:THE )?(?P<boro>MANHATTAN|BRONX|BROOKLYN|QUEENS|STATEN ISLAND|NEW YORK)"
    r"[ ,]+(?:NY|NEW YORK|NYC|NEW YORK CITY)"
    r"|(?:NYC|NEW YORK CITY)(?:[ ,]+(?:NY|NEW YORK))?"
    r"|(?P<postal>NEW YORK)(?= 10[012]\d{2}))"
    r"(?:[ ,]+(?P<zip>\d{5})(?:-\d{4})?)?"
    r"(?:[ ,]+(?:US|USA|UNITED STATES(?: OF AMERICA)?))?$"
)
_TYPES = {
    "ST": "STREET",
    "AVE": "AVENUE",
    "AV": "AVENUE",
    "RD": "ROAD",
    "DR": "DRIVE",
    "BLVD": "BOULEVARD",
    "SQ": "SQUARE",
    "PL": "PLACE",
    "PKWY": "PARKWAY",
    "HWY": "HIGHWAY",
    "LN": "LANE",
    "TER": "TERRACE",
    "CT": "COURT",
}


def _normalize(text):
    return " ".join(text.strip(' ?!"').upper().replace(".", "").replace("’", "'").split())


def match(text: str) -> bool:
    """Require an explicit city or borough and state. NY state alone is insufficient."""
    return bool(_SUFFIX.search(_normalize(text)))


def _address(text):
    value = _normalize(text)
    location = _SUFFIX.search(value)
    if not location:
        raise ValueError
    line = value[: location.start()].strip(' ,"')
    if not re.fullmatch(r"[0-9]{1,6}(?:-[0-9]{1,5})?[A-Z]? [A-Z0-9 '-]{2,75}", line):
        raise ValueError
    if not re.search("[A-Z]", line.split(" ", 1)[1]):
        raise ValueError
    words = line.split()
    words[-1] = _TYPES.get(words[-1], words[-1])
    if len(words) >= 4:
        words[1] = {"E": "EAST", "W": "WEST", "N": "NORTH", "S": "SOUTH"}.get(words[1], words[1])
    if words[-1] in ("STREET", "AVENUE"):
        words[-2] = re.sub(r"^([0-9]+)(?:ST|ND|RD|TH)$", r"\1", words[-2])
    args = {"address": " ".join(words)}
    boro = location["boro"] or location["postal"]
    if boro:
        args["borough"] = _CODES[boro]
    if location["zip"]:
        args["zipcode"] = location["zip"]
    return args


def _url(filters):
    return _ENDPOINT + urlencode({"$select": _FIELDS, **filters, "$limit": 6})


def _integer(value):
    if re.fullmatch(r"[0-9]{1,15}(?:\.0+)?", str(value)):
        return int(str(value).split(".")[0])
    return 0


def _label(item, key):
    value = item.get(key)
    return " ".join(value.split())[:155] if isinstance(value, str) else ""


def _row(item, filters):
    if not isinstance(item, dict) or any(str(item.get(k)) != v for k, v in filters.items()):
        raise ValueError
    boro = item["borough"]
    bbl = str(_integer(item["bbl"]))
    if len(bbl) != 10 or bbl[0] != _BBL_PREFIX.get(boro):
        raise ValueError
    url = _url({"bbl": bbl})
    if not r.public_url(url):
        raise ValueError
    title = f"{item['address']}, {_BOROS[boro]}, NY · BBL {bbl}"
    facts = []
    if owner := _label(item, "ownername"):
        facts.append("Listed owner " + owner)
    if assessed := _integer(item.get("assesstot")):
        facts.append(f"Assessed ${assessed:,}")
    if area := _integer(item.get("lotarea")):
        facts.append(f"Lot {area:,} sq ft")
    if built := _integer(item.get("yearbuilt")):
        facts.append(f"Year built {built}")
    if zone := _label(item, "zonedist1"):
        facts.append("Zoning " + zone)
    facts.append(("NYC PLUTO " + _label(item, "version")).strip())
    return dict(source="metro", title=title, url=url, text=" · ".join(facts), date="")


def lookup(address: str) -> r.Run:
    digest = ""

    def finish(status, detail, rows=None):
        return r.Run("metro", address, r.now(), r.STATUS[status], detail, rows or [], digest)

    try:
        filters = _address(address)
    except ValueError:
        return finish("SKIPPED", "Use a numbered street address with the NYC borough and NY.")
    try:
        raw = r.fetch(_url(filters), {})
        digest = hashlib.sha256(raw).hexdigest()
        items = json.loads(raw)
        if not isinstance(items, list):
            raise ValueError
        if not items:
            return finish("NOT_FOUND", "No exact primary tax-lot address in NYC PLUTO.")
        rows = [_row(item, filters) for item in items[:5]]
        if len(items) > 5:
            return finish("PARTIAL", "Additional tax lots may match. Include borough and ZIP.", rows)
        return finish("FOUND", "NYC PLUTO tax lots. Verify title against recorded deeds.", rows)
    except HTTPError as exc:
        exc.close()
        status = "BLOCKED" if exc.code in (401, 403, 429) else "UNAVAILABLE"
        return finish(status, f"NYC Open Data returned HTTP {exc.code}.")
    except OSError:
        return finish("UNAVAILABLE", "NYC Open Data did not respond.")
    except (ValueError, KeyError, TypeError, RecursionError):
        return finish("ERROR", "Could not validate the NYC tax-lot response.")
