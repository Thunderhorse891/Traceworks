"""Synthetic HM Land Registry responses, no network traffic."""

import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import research as r
import sales


def transfer(number=1, day="2011-08-10", amount="82500"):
    return {
        "id": {"type": "literal", "value": f"12345678-ABCD-1234-5678-{number:012d}"},
        "date": {"type": "literal", "value": day},
        "price": {"type": "literal", "value": amount},
        "type": {"type": "uri", "value": sales._COMMON + "flat-maisonette"},
        "tenure": {"type": "uri", "value": sales._COMMON + "leasehold"},
        "ignored": {"type": "literal", "value": "confidential"},
    }


class PricePaidTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(r, "fetch")
        self.fetch = patcher.start()
        self.addCleanup(patcher.stop)

    def respond(self, records):
        self.fetch.return_value = json.dumps({"results": {"bindings": records}}).encode()
        return sales.lookup("ec1v3ap")

    def test_extracts_full_code_only(self):
        for query, expected in [
            ("Recent sales for ec1v3ap?", "EC1V 3AP"),
            ("house prices in cf10  1aa, Cardiff", "CF10 1AA"),
            ("B1 1AA", "B1 1AA"),
            ("w1a1aa", "W1A 1AA"),
            ("SA1 2AA, sa12aa", "SA1 2AA"),
            ("EC1V", ""),
            ("BT1 1AA", ""),
            ("EH1 2NG", ""),
            ("SW1A 1AA or B1 2AA", ""),
            ("M5V 2T6", ""),
            ("B1 2CC", ""),
            ("longwordB1 2AA", ""),
        ]:
            with self.subTest(query=query):
                self.assertEqual(sales.match(query), expected)

    def test_no_arbitrary_query(self):
        for term in (None, "", "subject name, EC1V 3AP", 'EC1V 3AP" } #', "EH1 2NG"):
            self.assertEqual(sales.lookup(term).status, "skipped")
        self.fetch.assert_not_called()

    def test_price_and_source(self):
        run = self.respond([transfer()])
        url, headers = self.fetch.call_args.args
        self.assertEqual(run.status, "found")
        self.assertEqual(run.digest, hashlib.sha256(self.fetch.return_value).hexdigest())
        self.assertEqual("landregistry.data.gov.uk", urlsplit(url).hostname)
        self.assertEqual(headers, {"Accept": "application/sparql-results+json"})
        query = parse_qs(urlsplit(url).query)["query"][0]
        self.assertIn('postcode "EC1V 3AP"', query)
        self.assertNotIn("street", query)
        self.assertIn("LIMIT 8", query)
        row = run.rows[0]
        self.assertEqual((row["source"], row["title"], row["date"]), ("sales", "£82,500", "2011-08-10"))
        self.assertEqual(row["text"], "Flat or maisonette · Leasehold")
        self.assertTrue(r.public_url(row["url"]))
        self.assertIn(transfer()["id"]["value"], row["url"])
        self.assertNotIn("confidential", str(run))

    def test_results_are_sorted_and_deduplicated_by_transaction(self):
        result = self.respond([transfer(), transfer(), transfer(2, "2019-03-25"), transfer(3)])
        self.assertEqual(
            [row["date"] for row in result.rows], ["2019-03-25", "2011-08-10", "2011-08-10"]
        )
        self.assertEqual(len(set(row["url"] for row in result.rows)), 3)

    def test_bad_data_never_becomes_a_negative_finding(self):
        self.assertEqual(self.respond([]).status, "not_found")
        errors = [None, transfer(day="2012-02-31"), transfer(amount="1.2"), transfer(amount="0")]
        fake = transfer()
        fake["id"]["value"] = "invalid ID"
        errors.append(fake)
        self.assertEqual(self.respond(errors).status, "error")
        run = self.respond(errors + [transfer()])
        self.assertEqual(run.status, "partial")
        self.assertEqual(len(run.rows), 1)
        self.fetch.return_value = b"<html>Please sign in</html>"
        self.assertEqual(sales.lookup("EC1V 3AP").status, "error")

    def test_outages_are_not_empty_results(self):
        self.fetch.side_effect = TimeoutError()
        self.assertEqual(sales.lookup("EC1V 3AP").status, "unavailable")
        self.fetch.side_effect = HTTPError("test", 429, "secret", {}, None)
        run = sales.lookup("EC1V 3AP")
        self.assertEqual(run.status, "blocked")
        self.assertNotIn("secret", str(run))


if __name__ == "__main__":
    unittest.main()
