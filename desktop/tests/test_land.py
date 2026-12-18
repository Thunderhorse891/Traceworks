"""Offline exercise of the production chat path, including all state and territory aliases."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import assistant as a
import research as r
import land
import sales
import parcels
import metro


class Geography(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(len(land.STATES), 52)
        self.assertGreaterEqual(len(land.WORLD), 52)
        self.assertGreaterEqual(len(land.COUNTRIES), 250)
        all_items = land.STATES + land.WORLD
        self.assertEqual(len({i["url"] for i in all_items}), len(all_items))
        for entry in all_items:
            self.assertTrue(r.public_url(entry["url"]))
            for alias in entry["aliases"]:
                with self.subTest(alias=alias):
                    suffix = alias.upper() if len(alias) == 2 else alias
                    if alias == "georgia":
                        suffix = "Georgia, USA" if entry in land.STATES else "country of Georgia"
                    text, links = land.registry("Deed records in " + suffix)
                    self.assertTrue(links, text)
                    self.assertEqual(entry["url"], links[0]["url"])
                    self.assertNotIn("login screen", text.lower())

    def test_openaddresses(self):
        self.assertEqual(len(land.CATALOG), 410)
        for site in land.CATALOG.values():
            self.assertTrue(r.public_url(site))
        for place, host in [
            ("Cook County, Illinois", "arcgis.com"),
            ("San Francisco County, CA", "sfgov.org"),
            ("France", "cadastre.data.gouv.fr"),
            ("New Zealand", "linz.govt.nz"),
        ]:
            with self.subTest(place=place):
                text, refs = land.registry("Land records in " + place)
                self.assertIn(host, refs[1]["url"])
                self.assertIn("OpenAddresses", refs[1]["title"])
        self.assertNotIn(
            "cookcountyil", str(land.registry("Parcel lookup in Cook County, Georgia, USA"))
        )

    def test_location_conflicts(self):
        checks = {
            "Georgia": "Do you mean",
            "Travis County, TX": "Texas",
            "Williamson County, TN": "Tennessee",
            "Washington, DC": "District of Columbia",
            "West Virginia": "West Virginia",
            "Scotland, United Kingdom": "ScotLIS",
            "Western Australia, Australia": "Landgate",
            "Mexico City, Mexico": "recognize Mexico",
            "Deeds in Tokyo, 日本": "Japan",
            "Ontario, Canada": "OnLand",
            "Tbilisi, Georgia": "National Agency",
            "Fulton County, Georgia, USA": "Georgia",
            "New South Wales, Australia": "New South Wales",
            "São Paulo, Brasil": "Brazil",
        }
        for location, expected in checks.items():
            with self.subTest(location=location):
                reply = a.reply(a.prepare("Where can I check a deed in " + location + "?"), None)
                self.assertIn(expected, reply.text)

    def test_offline_plus_code(self):
        with patch.object(r, "fetch", side_effect=AssertionError):
            p = a.prepare("Decode Plus Code 849VCWC8+R9")
            self.assertTrue(p.local)
            resp = a.reply(p, None)
            self.assertIn("37.42", resp.text)
            self.assertTrue(r.public_url(resp.sources[0]["url"]))

    def test_never_lookup_person_as_property(self):
        for q in [
            "Who owns property in Miami?",
            "Find parcels owned by Example Person in France",
            "owner search in Canada",
            "property search in Ohio",
        ]:
            self.assertTrue(a.prepare(q).local)
        for q in [
            "Map test@example.org",
            "Map 100 Case Street, client data, TX",
            "Map https://example.org",
            "Who owns Example LLC?",
        ]:
            with self.assertRaises(ValueError):
                a.prepare(q)

    def test_property_routes(self):
        checks = {
            "Who owns 700 Lavaca St, Travis County, TX?": ("address", "700 Lavaca St"),
            "Property ID 194308 in Travis County, TX": ("id", "194308"),
            "Williamson County Texas Parcel #R015059": ("id", "R015059"),
            "Parcel ID 99999 in Williamson County, TN": ("id-guide", ""),
            'Who owns "1 Centre Street" in NYC?': ("metro", "1 Centre Street, NYC"),
            "Who owns 1 Centre Street, New York, NY 10007?": (
                "metro",
                "1 Centre Street, New York, NY 10007",
            ),
            "12-34 Test Street, Queens, NY": ("metro", "12-34 Test Street, Queens, NY"),
            "Map 1600 Pennsylvania Ave NW, Washington, DC 20500": (
                "us",
                "1600 Pennsylvania Ave NW, Washington, DC 20500",
            ),
            "Sale prices EC1V 3AP": ("sales", "EC1V 3AP"),
            "Map “Eiffel Tower, Paris, France”": ("world", "Eiffel Tower, Paris, France"),
            "Map München, Deutschland": ("world", "München, Deutschland"),
        }
        for q, pair in checks.items():
            with self.subTest(q=q):
                p = a.prepare(q)
                self.assertEqual((p.kind, p.query), pair)

    def test_ambiguous_parcels(self):
        record = dict(title="Parcel A", text="Listed owner Fictitious", url="https://example.org/item")
        result = r.Run("parcel", "123", r.now(), "partial", "", [record])
        with patch.object(parcels, "lookup", return_value=result):
            reply = a.reply(a.prepare("Parcel ID 123 in Travis County, TX"), None)
            self.assertIn("incomplete", reply.text)
            self.assertNotIn("Fictitious", reply.text)
        with patch.object(
            metro, "lookup", return_value=r.Run("metro", "", r.now(), "found", "", [record])
        ):
            reply = a.reply(a.prepare("100 Test St, NYC"), None)
            self.assertIn("Fictitious", reply.text)
            self.assertIn("recorded deed", reply.text)

    def test_sales_scope(self):
        row = dict(title="£101", date="2020-02-01", text="Flat", url="https://example.org/transaction")
        with patch.object(
            sales, "lookup", return_value=r.Run("sales", "", r.now(), "found", "", [row])
        ) as lookup:
            reply = a.reply(a.prepare("Sales in EC1V 3AP, England"), None)
            lookup.assert_called_once_with("EC1V 3AP")
            self.assertIn("£101", reply.text)
            self.assertIn(sales.ATTRIBUTION, reply.text)
            self.assertIn("different properties", reply.text)

    def test_census_map_is_not_a_title(self):
        row = dict(
            matchedAddress="100 SAMPLE ST, ALBANY, NY",
            coordinates=dict(x=-73.7, y=42.6),
            geographies={"Counties": [dict(NAME="Albany County")]},
        )
        with patch.object(
            r, "fetch", return_value=json.dumps(dict(result=dict(addressMatches=[row]))).encode()
        ) as seen:
            reply = a.reply(a.prepare("Who owns 100 Sample St, Albany, NY?"), None)
            self.assertIn("Albany County", reply.text)
            self.assertIn("unverified", reply.text)
            self.assertIn("Plus Code", reply.text)
            self.assertEqual(
                parse_qs(urlsplit(seen.call_args.args[0]).query)["address"],
                ["100 Sample St, Albany, NY"],
            )

    def test_photon_street_and_country(self):
        def feature(number, street, code):
            return dict(
                geometry=dict(coordinates=[0, 51]),
                properties=dict(countrycode=code, housenumber=number, street=street),
            )

        rows = [
            feature("10", "Other Street", "GB"),
            feature("10", "Downing Street", "GB"),
            feature("10", "Downing Street", "AU"),
        ]
        with patch.object(r, "fetch", return_value=json.dumps(dict(features=rows)).encode()):
            reply = a.reply(a.prepare("Map 10 Downing Street, London, UK"), None)
            self.assertNotIn("several", reply.text)
            self.assertIn("Downing", reply.text)
            self.assertNotIn("Other Street", reply.text)
        with patch.object(r, "fetch", side_effect=TimeoutError):
            reply = a.reply(a.prepare("Map 10 Downing Street, London, UK"), None)
            self.assertIn("Land Registry", reply.text)
            self.assertNotIn("No clear", reply.text)

    def test_clarification(self):
        with patch.object(r, "fetch", side_effect=AssertionError):
            first = a.reply(a.prepare("Where can I find a deed?"), None)
            self.assertEqual(first.pending, "Property")
            second = a.reply(a.prepare("Ontario, Canada", first), None, first)
            self.assertIn("OnLand", second.text)
