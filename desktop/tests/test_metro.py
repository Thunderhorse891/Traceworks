"""Offline fixtures for NYC tax-lot responses."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import metro
import research as r


ADDRESS = "1 Example St., New York, NY 10007"
SAMPLE = {
    "address": "1 EXAMPLE STREET",
    "borough": "MN",
    "bbl": "1001230001.00000000",
    "zipcode": "10007",
    "ownername": "TEST OFFICE",
    "lotarea": "24000",
    "assesstot": "2500000.00000",
    "yearbuilt": "1900",
    "zonedist1": "C6-4",
    "version": "25v2",
    "notes": "Omit this",
    "url": "https://unrelated.example.com/",
}


class TestNYC(unittest.TestCase):
    def setUp(self):
        reader = patch.object(r, "fetch")
        self.fetch = reader.start()
        self.addCleanup(reader.stop)

    def respond(self, *rows):
        self.fetch.return_value = json.dumps(rows).encode()

    def test_explicit_city_and_borough_detection(self):
        for suffix in [
            "NYC",
            "New York City",
            "New York, NY",
            "Manhattan, NY 10007",
            "Brooklyn NY",
            "Bronx, New York",
            "Queens, NY, USA",
            "Staten Island, NY",
            "New York 10007",
        ]:
            self.assertTrue(metro.match(f"Who owns 1 Example St, {suffix}?"), suffix)
        for suffix in ["New York", "NY", "Albany, NY", "Manhattan, KS", "Brooklyn, CT", "NYC Blvd, TX"]:
            self.assertFalse(metro.match(f"1 Example St, {suffix}"), suffix)

    def test_exact_query_and_lot_link(self):
        self.respond(SAMPLE)
        result = metro.lookup(ADDRESS)
        self.assertEqual(result.status, r.STATUS["FOUND"])
        self.assertEqual(result.source, "metro")
        url, headers = self.fetch.call_args.args
        self.assertEqual(headers, {})
        self.assertEqual(urlsplit(url).hostname, "data.cityofnewyork.us")
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query["address"], ["1 EXAMPLE STREET"])
        self.assertEqual(query["borough"], ["MN"])
        self.assertEqual(query["zipcode"], ["10007"])
        self.assertEqual(query["$limit"], ["6"])
        self.assertNotIn("$where", query)
        (row,) = result.rows
        self.assertIn("BBL 1001230001", row["title"])
        self.assertIn("TEST OFFICE", row["text"])
        self.assertIn("Assessed $2,500,000", row["text"])
        self.assertIn("Lot 24,000 sq ft", row["text"])
        self.assertIn("Year built 1900", row["text"])
        self.assertIn("Zoning C6-4", row["text"])
        self.assertIn("25v2", row["text"])
        self.assertNotIn("Omit this", str(row))
        self.assertTrue(r.public_url(row["url"]))
        self.assertEqual(urlsplit(row["url"]).hostname, "data.cityofnewyork.us")
        self.assertEqual(parse_qs(urlsplit(row["url"]).query)["bbl"], ["1001230001"])
        self.assertTrue(all(isinstance(v, str) for v in row.values()))

    def test_queens_address_and_missing_fields(self):
        self.respond({"address": "12-34 EAST 45 STREET", "borough": "QN", "bbl": "4001230001"})
        result = metro.lookup("12-34 E 45th St, Queens, NY")
        (row,) = result.rows
        self.assertIn("Queens", row["title"])
        self.assertEqual("NYC PLUTO", row["text"])

    def test_no_person_or_freeform_lookups(self):
        for raw in [
            "Test Office, NYC",
            "1 Example Street, Albany, NY",
            "1 % Street, NYC",
            "1 Main St, NYC & extra",
            "1 Main St; query, New York, NY",
        ]:
            self.assertEqual(metro.lookup(raw).status, r.STATUS["SKIPPED"])
        self.fetch.assert_not_called()

    def test_provider_mismatch_fails_closed(self):
        for values in [
            dict(bbl="not a lot"),
            dict(bbl="5000000001"),
            dict(borough="BK"),
            dict(zipcode="10001"),
            dict(address="2 EXAMPLE STREET"),
        ]:
            self.respond(dict(SAMPLE, **values))
            result = metro.lookup(ADDRESS)
            self.assertEqual(result.status, r.STATUS["ERROR"])
            self.assertEqual(result.rows, [])

    def test_capture_multiple_and_limited_results(self):
        self.respond(*[dict(SAMPLE, bbl=str(1001230010 + n)) for n in range(6)])
        result = metro.lookup(ADDRESS)
        self.assertEqual(result.status, r.STATUS["PARTIAL"])
        self.assertEqual(len(result.rows), 5)

    def test_failures_and_empty_results_are_distinct(self):
        self.respond()
        self.assertEqual(metro.lookup(ADDRESS).status, r.STATUS["NOT_FOUND"])
        self.fetch.return_value = b'{"error": true}'
        self.assertEqual(metro.lookup(ADDRESS).status, r.STATUS["ERROR"])
        self.fetch.side_effect = HTTPError("", 429, "", {}, None)
        self.assertEqual(metro.lookup(ADDRESS).status, r.STATUS["BLOCKED"])
        self.fetch.side_effect = TimeoutError()
        self.assertEqual(metro.lookup(ADDRESS).status, r.STATUS["UNAVAILABLE"])


if __name__ == "__main__":
    unittest.main()
