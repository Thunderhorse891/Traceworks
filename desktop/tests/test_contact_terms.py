"""Offline examples using reserved domains and fictional numbers."""

from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from contact_terms import parse, matches


class ContactTerms(unittest.TestCase):
    def test_search_forms(self):
        for value in ("unit@example.org", "202-555-0100"):
            term = parse(value)
            self.assertIsNotNone(term)
            self.assertEqual(parse("Find public profiles for " + value), term)
            self.assertEqual(parse(f'OSINT on "{value}"'), term)

    def test_one_email(self):
        address = "test+tag@example.org"
        for prompt in (
            "TEST+tag@example.org",
            f"Find {address} online",
            f"Search public information for “{address}”?",
            f"Look up email: {address}",
            f"Please search for '{address}'",
        ):
            with self.subTest(prompt=prompt):
                term = parse(prompt)
                self.assertEqual(
                    (term.kind, term.value, term.variants),
                    ("email", address, (address,)),
                )
                self.assertNotIn(address, term.masked + repr(term))
                with self.assertRaises(FrozenInstanceError):
                    term.value = "no"

    def test_phone(self):
        for value in (
            "2025550100",
            "1-202-555-0100",
            "+1 (202) 555-0100",
            "(202)555-0100",
            "202.555.0100",
            "202 555 0100",
        ):
            with self.subTest(value=value):
                term = parse("Search public information for " + value)
                self.assertEqual(term.kind, "phone")
                self.assertEqual(term.value, "+12025550100")
                self.assertIn("202-555-0100", term.variants)
                self.assertIn(value, term.variants)
                self.assertNotIn("202", term.masked)
                self.assertTrue(term.masked.endswith("00"))
                self.assertNotIn("0100", term.masked)
        self.assertEqual(parse("phone: 202-555-0100").value, "+12025550100")

    def test_international_prefix(self):
        for prefix in ("+", "00"):
            value = prefix + "44 20 7946 0001"
            term = parse("find " + value + " online")
            self.assertEqual(term.value, "+442079460001")
            self.assertTrue(matches(term, "Tel. +44 (20) 7946-0001"))
            self.assertFalse(matches(term, "020 7946 0001"))

    def test_unrelated(self):
        for prompt in (
            "Who is Ada Lovelace?",
            "Find public profiles for @NASA",
            "@nasa.org",
            "Who owns 700 Lavaca St?",
            "Map 123 Main St, Sample City, TX 00000",
            "Who owns 123 Main St, Sample City, TX 00000-0001?",
            "What is NASA?",
            "Parcel number 2025550100",
            "Property ID 202-555-0100",
            "Case 2025550100",
            "Find companies named Example",
            "Find @NASA online",
            "",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(parse(prompt))

    def test_malformed_sensitive_and_ambiguous(self):
        for value in (
            "name@example",
            "name..a@example.org",
            "bad @ example.org",
            "a@example..org",
            "a@example.org and b@example.org",
            "my client a@example.org",
            "202-555-0100 and 202-555-0101",
            "email: 2025550100",
            "phone: a@example.org",
            "a@example.org 2025550100",
            "private 2025550100",
            "202-555-0100 ext 12",
            "202-555-0100 or a@example.org",
            "202-5555",
            "0000000000",
            "020 7946 0001",
            "+000012345678",
            "(202 555-0100",
            "+44-20-7946-0001-123456",
            "111-22-3333",
            "123 456 7890",
            "phone: not known",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse(value)

    def test_exact_email(self):
        term = parse("test@example.org")
        for text in (
            '"test@example.org"',
            "'Test@Example.org'",
            "See <test@example.org>.",
            "test@example.org.",
        ):
            self.assertTrue(matches(term, text), text)
        for text in (
            "prefix.test@example.org",
            "othertest@example.org",
            "name+test@example.org",
            "test@example.org.uk",
            "test@example.org-suffix",
            "test@example.orgunit",
            "x'test@example.org",
        ):
            self.assertFalse(matches(term, text), text)

    def test_exact_phone(self):
        term = parse("(202) 555-0100")
        for value in (
            "Tel. +1 (202) 555-0100.",
            "202.555.0100",
            "12025550100",
            "202 555 0100",
            "202-555-0100",
        ):
            self.assertTrue(matches(term, value), value)
        for value in (
            "202-555-0101",
            "555-0100",
            "20255501007",
            "+44 202 555 0100",
            "202-555-0100-8",
            "x2025550100",
            "2025550100z",
            "212025550100",
        ):
            self.assertFalse(matches(term, value), value)
