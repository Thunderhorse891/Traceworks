"""Recent HM Land Registry Price Paid transactions for an England or Wales postcode.

Source model and query examples: https://landregistry.data.gov.uk/app/doc/ppd/
No owner names, street addresses, or other question text are requested.
"""

from __future__ import annotations

import hashlib
import json
import re
import zlib
from datetime import date
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode

import research as r

ATTRIBUTION = (
    "Contains HM Land Registry data © Crown copyright and database right 2021. "
    "This data is licensed under the Open Government Licence v3.0."
)
_ENDPOINT = "https://landregistry.data.gov.uk/landregistry/query?"
_LIMIT = 8
_AREAS = frozenset(
    """AL B BA BB BD BH BL BN BR BS CA CB CF CH CM CO CR CT CV CW DA DE DH DL DN DT DY
    E EC EN EX FY GL GU HA HD HG HP HR HU HX IG IP KT L LA LD LE LL LN LS LU M ME MK
    N NE NG NN NP NR NW OL OX PE PL PO PR RG RH RM S SA SE SG SK SL SM SN SO SP SR SS
    ST SW SY TA TD TF TN TQ TR TS TW UB W WA WC WD WF WN WR WS WV YO""".split()
)
_CODE = re.compile(
    r"(?<![\w@])([A-Z]{1,2})([0-9][0-9A-Z]?)\s*([0-9][ABD-HJLNP-UW-Z]{2})(?![\w@])",
    re.I | re.ASCII,
)
_ID = re.compile(r"[0-9A-F]{8}-(?:[0-9A-F]{4}-){3}[0-9A-F]{12}")
_COMMON = "http://landregistry.data.gov.uk/def/common/"
_TYPES = {
    "flat-maisonette": "Flat or maisonette",
    "terraced": "Terraced",
    "semi-detached": "Semi-detached",
    "detached": "Detached",
    "other": "Other property",
}
_TENURES = {"freehold": "Freehold", "leasehold": "Leasehold"}


def match(text: str) -> str:
    """Recognize a single full postcode in a question, without claiming it exists."""
    if not isinstance(text, str):
        return ""
    codes = set()
    for area, district, unit in _CODE.findall(text):
        area, district, unit = area.upper(), district.upper(), unit.upper()
        if area not in _AREAS:
            return ""
        codes.add(f"{area}{district} {unit}")
    return codes.pop() if len(codes) == 1 else ""


def _url(code: str) -> str:
    # Only a validated ASCII postcode may enter a query. Do not send the question.
    query = f"""PREFIX lrppi: <http://landregistry.data.gov.uk/def/ppi/>
PREFIX lrcommon: <http://landregistry.data.gov.uk/def/common/>
SELECT ?id ?price ?date ?type ?tenure WHERE {{
  ?address lrcommon:postcode "{code}".
  ?sale lrppi:propertyAddress ?address ; lrppi:pricePaid ?price ; lrppi:transactionDate ?date ;
        lrppi:transactionId ?id .
  OPTIONAL {{ ?sale lrppi:propertyType ?type }}
  OPTIONAL {{ ?sale lrppi:estateType ?tenure }}
}} ORDER BY DESC(?date) ?id LIMIT {_LIMIT}"""
    return _ENDPOINT + urlencode({"query": query, "output": "json"})


def _citation(uid: str) -> str:
    # Reproduce this one transaction via the public registry's read-only endpoint.
    query = f"""PREFIX ppi: <http://landregistry.data.gov.uk/def/ppi/>
SELECT ?sale ?amount ?date WHERE {{
    VALUES ?sale {{ <http://landregistry.data.gov.uk/data/ppi/transaction/{uid}/current> }}
    ?sale ppi:pricePaid ?amount ; ppi:transactionDate ?date .
}}"""
    return _ENDPOINT + urlencode({"query": query, "output": "json"})


def _value(item: dict, field: str, kind: str = "literal") -> str:
    value = item.get(field)
    if isinstance(value, dict) and value.get("type") == kind and isinstance(value.get("value"), str):
        return value["value"]
    return ""


def _parse(raw: bytes) -> tuple[list[dict], int]:
    payload = json.loads(raw.decode("utf-8-sig"))
    if (
        not isinstance(payload, dict)
        or "error" in payload
        or not isinstance(payload.get("results"), dict)
    ):
        raise ValueError("Invalid registry response")
    results = payload["results"].get("bindings")
    if not isinstance(results, list) or len(results) > _LIMIT:
        raise ValueError("Invalid result set")
    rows = {}
    omitted = 0
    for entry in results:
        if not isinstance(entry, dict):
            omitted += 1
            continue
        uid = _value(entry, "id")
        amount = _value(entry, "price")
        sold = _value(entry, "date")
        if not _ID.fullmatch(uid) or not re.fullmatch(r"[1-9][0-9]{0,12}", amount):
            omitted += 1
            continue
        try:
            day = date.fromisoformat(sold)
        except ValueError:
            omitted += 1
            continue
        if sold != day.isoformat() or day.year < 1995 or day > date.today():
            omitted += 1
            continue
        kind = _TYPES.get(_value(entry, "type", "uri").removeprefix(_COMMON))
        tenure = _TENURES.get(_value(entry, "tenure", "uri").removeprefix(_COMMON))
        info = " · ".join(value for value in (kind, tenure) if value)
        rows[uid] = dict(
            source="sales",
            title=f"£{int(amount):,}",
            date=sold,
            text=info or "Recorded sale",
            url=_citation(uid),
        )
    return sorted(rows.values(), key=lambda entry: entry["date"], reverse=True), omitted


def lookup(code: str) -> r.Run:
    """Return up to eight latest reported transactions, never a valuation or title search."""
    normalized = match(code)
    if not normalized or not _CODE.fullmatch(code.strip()):
        return r.Run("sales", "", r.now(), r.STATUS["SKIPPED"], "Use one England or Wales postcode", [])
    try:
        raw = r.fetch(_url(normalized), {"Accept": "application/sparql-results+json"})
        rows, omitted = _parse(raw)
        if omitted:
            status = r.STATUS["PARTIAL"] if rows else r.STATUS["ERROR"]
            detail = f"{len(rows)} returned · {omitted} invalid records omitted"
        elif rows:
            status = r.STATUS["FOUND"]
            detail = f"{len(rows)} recorded sales returned · latest {_LIMIT} at most"
        else:
            status, detail = r.STATUS["NOT_FOUND"], "No published price paid records returned"
        return r.Run(
            "sales", normalized, r.now(), status, detail, rows, hashlib.sha256(raw).hexdigest()
        )
    except HTTPError as exc:
        status = r.STATUS["BLOCKED"] if exc.code in {401, 403, 429} else r.STATUS["UNAVAILABLE"]
        detail = "Rate limited" if exc.code == 429 else "Registry unavailable"
        exc.close()
    except (OSError, EOFError, HTTPException):
        status, detail = r.STATUS["UNAVAILABLE"], "Registry connection failed or timed out"
    except (ValueError, RecursionError, zlib.error):
        status, detail = r.STATUS["ERROR"], "Could not validate registry response"
    return r.Run("sales", normalized, r.now(), status, detail, [])
