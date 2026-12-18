"""Synthetic appraisal fixtures only. Every test intercepts outbound requests."""

from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import parcels
import research as r


TRAVIS = {
    "situs_address": "100   TEST AVE   78701",
    "situs_city": " ",
    "PROP_ID": 12345,
    "tcad_acres": 1.74880004,
    "deed_date": 1277164800000,
    "assessed_val": 400000,
    "market_value": 450000,
    "py_owner_name": "TEST CITY",
    "py_address": "Never show",
    "hyperlink": "https://unrelated.example.com/",
}
WILLIAMSON = {
    "SITEADDRESS": "100 EXAMPLE ST, TAYLOR, TX  76574",
    "PARCELID": "R001234",
    "PropertyID": "123",
    "AssessedAc": "1.35",
    "CNTASSDVAL": 0,
    "LASTUPDATE": 1797486976000,
    "OWNERNME1": "TEST DISTRICT",
    "PSTLADDRESS": "Never show",
}


def decoded(url):
    return {key: value[0] for key, value in parse_qs(urlsplit(url).query).items()}


class TestParcels(unittest.TestCase):
    def setUp(self):
        mock = patch.object(r, "fetch")
        self.fetch = mock.start()
        self.addCleanup(mock.stop)

    def respond(self, *features, **info):
        data = dict(features=[{"attributes": a} for a in features], **info)
        self.fetch.return_value = json.dumps(data).encode()

    def test_travis_address_and_citation(self):
        self.respond(TRAVIS)
        run = parcels.lookup("Travis", "address", "100 Test Avenue, Austin, Texas 78701")
        self.assertEqual(run.status, r.STATUS["FOUND"])
        self.assertEqual(run.digest, sha256(self.fetch.return_value).hexdigest())
        url, headers = self.fetch.call_args.args
        self.assertEqual(headers, {})
        self.assertEqual(urlsplit(url).hostname, "gis.traviscountytx.gov")
        q = decoded(url)
        self.assertEqual(q["where"], "situs_num='100' AND situs_address LIKE '100%TEST%AVE%'")
        self.assertEqual(q["resultRecordCount"], "5")
        self.assertEqual(q["returnGeometry"], "false")
        self.assertNotIn("py_address", q["outFields"])
        (row,) = run.rows
        self.assertEqual(row["source"], "parcel")
        self.assertTrue(all(isinstance(s, str) for s in row.values()))
        self.assertEqual(row["date"], "2010-06-22")
        self.assertIn("TEST CITY", row["text"])
        self.assertIn("1.7488 acres", row["text"])
        self.assertIn("City unavailable", row["text"])
        self.assertIn("Assessed $400,000", row["text"])
        self.assertIn("Market value $450,000", row["text"])
        self.assertNotIn("Never show", str(row))
        self.assertTrue(r.public_url(row["url"]))
        self.assertEqual(urlsplit(row["url"]).hostname, urlsplit(url).hostname)
        self.assertEqual(decoded(row["url"])["where"], "PROP_ID=12345")

    def test_williamson_parcel_and_property_id(self):
        self.respond(WILLIAMSON)
        for kind, query in [
            ("address", "100 Example St., Taylor, TX 76574-9999"),
            ("address", "100 Example Street Taylor TX 76574, USA"),
            ("id", "r001234"),
            ("id", "123"),
        ]:
            with self.subTest(value=query):
                run = parcels.lookup("WILLIAMSON", kind, query)
                self.assertEqual(run.status, r.STATUS["FOUND"])
                (row,) = run.rows
                self.assertIn("R001234", row["title"])
                self.assertIn("Property ID 123", row["text"])
                self.assertIn("Listed owner TEST DISTRICT", row["text"])
                self.assertIn("1.35 acres", row["text"])
                self.assertIn("GIS updated 2026-12-17", row["text"])
                self.assertNotIn("$0", row["text"])
                self.assertNotIn("Never show", str(row))
                q = decoded(self.fetch.call_args.args[0])
                self.assertNotIn("PSTL", q["outFields"])
                self.assertNotIn("OWNER", q["where"])
                self.assertEqual(urlsplit(row["url"]).hostname, "services1.arcgis.com")

    def test_id_can_identify_a_parcel_with_no_site_address_or_owner(self):
        self.respond(dict(TRAVIS, situs_address=None, py_owner_name=None, deed_date=None))
        run = parcels.lookup("Travis", "id", "12345")
        (row,) = run.rows
        self.assertEqual(row["date"], "")
        self.assertNotIn("owner", row["text"])
        self.assertEqual(row["title"], "Travis County, TX · Parcel 12345")

    def test_recheck_provider_results_locally(self):
        self.respond(WILLIAMSON)
        for kind, query in [
            ("id", "R001235"),
            ("address", "100 Example Street, Leander"),
            ("address", "100 Example Street Round Rock, TX"),
            ("address", "100 Example Street, Taylor, TX 76575"),
            ("address", "100 Example Street #2"),
            ("address", "100 Example Way"),
        ]:
            with self.subTest(value=query):
                run = parcels.lookup("Williamson", kind, query)
                self.assertEqual(run.rows, [])
                self.assertEqual(run.status, r.STATUS["NOT_FOUND"])

    def test_reject_nonparcel_searches_locally(self):
        self.assertTrue(parcels.available("Travis"))
        self.assertFalse(parcels.available("Unknown"))
        for county, kind, value in [
            ("Unknown", "address", "100 Example St"),
            ("Travis", "owner", "TEST CITY"),
            ("Travis", "address", "Lavaca"),
            ("Travis", "address", "100 %"),
            ("Travis", "address", "100 A_"),
            ("Travis", "id", "1 OR 1=1"),
            ("Williamson", "id", "X' OR '1'='1"),
        ]:
            self.assertEqual(parcels.lookup(county, kind, value).status, r.STATUS["SKIPPED"])
        self.fetch.assert_not_called()

    def test_valid_apostrophe_is_escaped(self):
        self.respond()
        run = parcels.lookup("Williamson", "address", "100 O’Brien Road")
        self.assertEqual(run.status, r.STATUS["NOT_FOUND"])
        self.assertEqual(
            decoded(self.fetch.call_args.args[0])["where"], "SITEADDRESS LIKE '100 O''BRIEN RD,%'"
        )

    def test_malformed_or_limited_results_are_incomplete(self):
        self.respond(TRAVIS, exceededTransferLimit=True)
        run = parcels.lookup("Travis", "id", "12345")
        self.assertEqual(run.status, r.STATUS["PARTIAL"])
        self.assertEqual(len(run.rows), 1)
        self.respond({"incorrect_fields": 1})
        self.assertEqual(parcels.lookup("Travis", "id", "12345").status, r.STATUS["PARTIAL"])

    def test_service_failures_are_never_negative_findings(self):
        for raw, expected in [
            (b'{"error":{"code":499}}', "BLOCKED"),
            (b'{"error":{"code":500}}', "UNAVAILABLE"),
            (b"<html>sign in</html>", "ERROR"),
            (b"{}", "ERROR"),
            (b"[]", "ERROR"),
            (TimeoutError(), "UNAVAILABLE"),
            (HTTPError("", 429, "", {}, None), "BLOCKED"),
        ]:
            with self.subTest(raw=raw):
                self.fetch.return_value = raw
                self.fetch.side_effect = raw if isinstance(raw, Exception) else None
                run = parcels.lookup("Travis", "id", "12345")
                self.assertEqual(run.status, r.STATUS[expected])
                self.assertEqual(run.rows, [])


if __name__ == "__main__":
    unittest.main()
