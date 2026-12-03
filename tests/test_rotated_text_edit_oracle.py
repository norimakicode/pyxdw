"""Regression against the XDWAPI 9.0.11 rotated text-edit oracle."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from pyxdw import XdwReader
from pyxdw.experimental import set_annotation_text_bytes
from pyxdw.lzh import decompress_lzh
from pyxdw.page_metadata import ber_fields


ROOT = Path(__file__).resolve().parents[1]
import os as _os
TESTDATA = Path(_os.environ.get("PYXDW_TESTDATA", ROOT / "testdata"))
ORACLE = TESTDATA / "rotated-textedit-api9-20261130" / "oracle-output"
CASES = tuple(
    f"R{rotation}_{length}"
    for rotation in (90, 180, 270)
    for length in ("short", "same", "long")
)


class RotatedTextEditOracleTest(unittest.TestCase):
    def setUp(self) -> None:
        if not all((ORACLE / case / "result.json").is_file() for case in CASES):
            self.skipTest("rotated text-edit oracle is not present")

    def test_rotated_text_edits_match_official_text_and_geometry(self) -> None:
        for case in CASES:
            with self.subTest(case=case):
                case_dir = ORACLE / case
                result = json.loads((case_dir / "result.json").read_text(encoding="utf-8"))
                self.assertEqual(result["api_version"], "9.0.11")
                self.assertEqual(result["status"], "pass")
                self.assertTrue(result["base_unchanged"])
                self.assertEqual(result["set_result"]["return"], 0)

                before = XdwReader(case_dir / "before.xdw")
                official = XdwReader(case_dir / "after.xdw")
                candidate = XdwReader(set_annotation_text_bytes(
                    before, 0, 0, result["case"]["attribute"]["value"]))
                actual_page, expected_page = candidate.pages[0], official.pages[0]
                self.assertEqual(actual_page.rotation, expected_page.rotation)
                self.assertEqual(len(actual_page.annotations), 1)
                self.assertEqual(len(expected_page.annotations), 1)
                actual, expected = actual_page.annotations[0], expected_page.annotations[0]
                self.assertEqual(actual.extract_text(), expected.extract_text())
                self.assertEqual(actual.position, expected.position)
                self.assertEqual(actual.size, expected.size)
                self.assertEqual(actual.subtype, expected.subtype)
                self.assertEqual(self._appearance_emf(actual), self._appearance_emf(expected))

    @staticmethod
    def _appearance_emf(annotation) -> bytes:
        raw = annotation.raw_metadata
        for _, _, record_start, record_end in ber_fields(raw):
            for tag, _, start, end in ber_fields(raw, record_start, record_end):
                if tag == b"\x87":
                    cache = {cache_tag: raw[cache_start:cache_end]
                             for cache_tag, _, cache_start, cache_end in ber_fields(raw, start, end)}
                    return decompress_lzh(cache[b"\x86"], int.from_bytes(cache[b"\x81"], "big"))
        raise AssertionError("annotation appearance cache is missing")


if __name__ == "__main__":
    unittest.main()
