"""Public Texas appraisal parcel layers. The caller must establish Texas first.

Only an exact parcel ID or numbered property address may initiate a lookup.
Filter returned features locally as well, since ArcGIS LIKE is a candidate search.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode

import research as r


_LAYERS = {
    "travis": (
        "https://gis.traviscountytx.gov/server1/rest/services/"
        "Boundaries_and_Jurisdictions/TCAD/MapServer/0",
        "situs_address,situs_city,PROP_ID,tcad_acres,deed_date,assessed_val,market_value,py_owner_name",
    ),
    "williamson": (
        "https://services1.arcgis.com/Xff0bbfp6vwIWmlU/arcgis/rest/services/"
        "WCAD_Tax_Parcels/FeatureServer/0",
        "SITEADDRESS,PARCELID,PropertyID,AssessedAc,CNTASSDVAL,LASTUPDATE,OWNERNME1",
    ),
}
_SHORT = {
    "STREET": "ST",
    "AVENUE": "AVE",
    "ROAD": "RD",
    "BOULEVARD": "BLVD",
    "LANE": "LN",
    "DRIVE": "DR",
    "CIRCLE": "CIR",
    "COURT": "CT",
    "PLACE": "PL",
    "TERRACE": "TER",
    "HIGHWAY": "HWY",
    "TRAIL": "TRL",
    "PARKWAY": "PKWY",
    "EXPRESSWAY": "EXPY",
    "NORTH": "N",
    "EAST": "E",
    "SOUTH": "S",
    "WEST": "W",
}
_CITIES = re.compile(
    r" (AUSTIN|BEE CAVE|CEDAR PARK|ELGIN|GEORGETOWN|HUTTO|LAGO VISTA|LAKEWAY|LEANDER|"
    r"LIBERTY HILL|MANOR|PFLUGERVILLE|ROUND ROCK|TAYLOR|WEST LAKE HILLS)$"
)


def available(county: str) -> bool:
    return county.casefold().strip() in _LAYERS


def _address(value):
    """Street, optional municipality, optional five-digit ZIP. Preserve unit qualifiers."""
    value = " ".join(value.upper().replace(".", "").replace("’", "'").split())
    value = re.sub(r"\b(?:USA|UNITED STATES)$", "", value).rstrip(", ")
    zipcode = re.search(r"\b(\d{5})(?:-\d{4})?$", value)
    if zipcode:
        value = value[: zipcode.start()].rstrip(", ")
    value = re.sub(r"\b(?:TX|TEXAS)$", "", value).rstrip(", ")
    street, _, city = value.partition(",")
    # A city following a street type may be written without the usual comma.
    if not city and (suffix := _CITIES.search(street)):
        before = street[: suffix.start()].split()
        if len(before) >= 3 and _SHORT.get(before[-1], before[-1]) in {*_SHORT.values(), "WAY"}:
            street, city = street[: suffix.start()], suffix[1]
    words = street.split()
    if not re.fullmatch(r"[0-9]{1,8}[A-Z]? [A-Z0-9 #'-]{2,80}", street):
        raise ValueError
    if not re.search("[A-Z]", street[street.index(" ") :]) or not re.fullmatch("[A-Z '-]{0,48}", city):
        raise ValueError
    if len(words) >= 4 and words[1] in ("NORTH", "EAST", "SOUTH", "WEST"):
        words[1] = _SHORT[words[1]]
    words[-1] = _SHORT.get(words[-1], words[-1])
    return " ".join(words), city.strip(), zipcode[1] if zipcode else ""


def _predicate(county, kind, value):
    if kind == "address":
        street, city, zipcode = _address(value)
        escaped = street.replace("'", "''")
        if county == "travis":
            # TCAD leaves several spaces for blank directional and unit columns.
            number = street.split()[0]
            where = f"situs_num='{number}' AND situs_address LIKE '{escaped.replace(' ', '%')}%'"
        else:
            where = f"SITEADDRESS LIKE '{escaped},%'"
        return where, (street, city, zipcode)
    if kind == "id":
        if county == "travis" and re.fullmatch("[0-9]{1,10}", value):
            return f"PROP_ID={int(value)}", str(int(value))
        if county == "williamson" and re.fullmatch("[A-Z]{0,2}[0-9]{1,12}", value):
            return f"PARCELID='{value}' OR PropertyID='{value}'", value
    raise ValueError


def _url(county, predicate, fmt="json"):
    endpoint, fields = _LAYERS[county]
    return (
        endpoint
        + "/query?"
        + urlencode(
            dict(
                where=predicate,
                outFields=fields,
                f=fmt,
                returnGeometry="false",
                resultRecordCount=5,
            )
        )
    )


def _clean(value):
    return " ".join(str(value).split())[:180] if isinstance(value, (str, int)) else ""


def _date(milliseconds):
    if isinstance(milliseconds, (int, float)) and milliseconds:
        try:
            return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).date().isoformat()
        except (ValueError, OverflowError, OSError):
            pass
    return ""


def _number(value):
    try:
        num = float(value)
        if math.isfinite(num) and num > 0:
            return num
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _row(county, kind, wanted, attributes):
    a = attributes
    travis = county == "travis"
    site = _clean(a["situs_address" if travis else "SITEADDRESS"])
    pid = _clean(a["PROP_ID" if travis else "PARCELID"])
    alt = "" if travis else _clean(a.get("PropertyID"))
    if kind == "id":
        if wanted not in (pid, alt):
            return None
    else:
        street, city, zipcode = _address(site)
        if travis:
            city = _clean(a.get("situs_city")).upper() or city
        if wanted[0] != street or (wanted[1] and city and wanted[1] != city):
            return None
        if wanted[2] and wanted[2] != zipcode:
            return None
    # Build a fixed-source record citation. Do not follow links provided in responses.
    record, _ = _predicate(county, "id", pid)
    url = _url(county, record, "pjson")
    if not r.public_url(url):
        raise ValueError
    title = f"{county.title()} County, TX · Parcel {pid}"
    if site:
        title += f" · {site}"
    facts = []
    if alt and alt != pid:
        facts.append("Property ID " + alt)
    owner = _clean(a.get("py_owner_name" if travis else "OWNERNME1"))
    if owner:
        facts.append("Listed owner " + owner)
    acres = _number(a.get("tcad_acres" if travis else "AssessedAc"))
    if acres:
        facts.append(f"{acres:,.6g} acres")
    assessed = _number(a.get("assessed_val" if travis else "CNTASSDVAL"))
    if assessed:
        facts.append(f"Assessed ${assessed:,.0f}")
    market = _number(a.get("market_value")) if travis else None
    if market:
        facts.append(f"Market value ${market:,.0f}")
    date = _date(a.get("deed_date" if travis else "LASTUPDATE"))
    if date:
        facts.append(("Deed date " if travis else "GIS updated ") + date)
    if kind == "address" and wanted[1] and not city:
        facts.append("City unavailable for comparison")
    return dict(source="parcel", title=title, text=" · ".join(facts), date=date, url=url)


def lookup(county: str, kind: str, value: str) -> r.Run:
    county = county.strip().casefold()
    query = " ".join(value.split())
    digest = ""

    def finish(status, detail, rows=None):
        return r.Run("parcel", query, r.now(), r.STATUS[status], detail, rows or [], digest)

    if not available(county):
        return finish("SKIPPED", "No direct appraisal layer for this county.")
    try:
        predicate, wanted = _predicate(county, kind, query.upper())
    except ValueError:
        return finish("SKIPPED", "Use a numbered street address or an exact property ID.")

    try:
        raw = r.fetch(_url(county, predicate), {})
        digest = hashlib.sha256(raw).hexdigest()
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
        if "error" in data:
            code = data["error"]["code"]
            if code in (401, 403, 429, 498, 499):
                return finish("BLOCKED", "The appraisal layer restricted public access.")
            return finish("UNAVAILABLE", "The appraisal layer could not run this query.")
        features = data["features"]
        if not isinstance(features, list):
            raise ValueError
        incomplete = data.get("exceededTransferLimit") or len(features) > 5
        rows = []
        for feature in features[:5]:
            try:
                row = _row(county, kind, wanted, feature["attributes"])
            except (KeyError, ValueError, TypeError, AttributeError):
                incomplete = True
                continue
            if row:
                rows.append(row)
        if incomplete:
            return finish("PARTIAL", "Incomplete appraisal results. Verify with the county.", rows)
        if not rows:
            return finish("NOT_FOUND", "No exact parcel match in this appraisal layer.")
        return finish("FOUND", "Appraisal record. Verify title with the county clerk.", rows)
    except HTTPError as exc:
        exc.close()
        status = "BLOCKED" if exc.code in (401, 403, 429) else "UNAVAILABLE"
        return finish(status, f"Appraisal service returned HTTP {exc.code}.")
    except (TimeoutError, OSError):
        return finish("UNAVAILABLE", "The appraisal service did not respond.")
    except (TypeError, ValueError, KeyError, RecursionError):
        return finish("ERROR", "Could not validate appraisal data.")
