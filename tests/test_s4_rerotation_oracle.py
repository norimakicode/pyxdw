"""Stepwise regression against the captured XDWAPI 9.0.11 S-4 oracle."""

from __future__ import annotations

import hashlib
import json
import struct
import unittest
from pathlib import Path

from pyxdw import XdwReader, XdwWriter
from pyxdw.annotation_text import _records
from pyxdw.lzh import decompress_lzh
from pyxdw.page_metadata import ber_fields


ROOT = Path(__file__).resolve().parents[1]
import os as _os
TESTDATA = Path(_os.environ.get("PYXDW_TESTDATA", ROOT / "testdata"))
ORACLES = (
    ("2026-10-20", TESTDATA / "s4-followup-api9"),
    ("2026-11-30", TESTDATA / "s4-followup-api9-rerun-20261130"),
)
CASES = ("T2", "T3", "T4", "T5", "T6")
CALL_ORDER_ORACLE = TESTDATA / "s4-v3-v4-api9-20261130" / "oracle-output" / "V3b"
SINGLE_CALL_ORACLE = TESTDATA / "s4-v3-v4-single-call-20261130" / "oracle-output"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class S4RerotationOracleTest(unittest.TestCase):
    """Compare every saved turn with its matching official API output."""

    def setUp(self) -> None:
        self.oracles = [
            (label, oracle)
            for label, oracle in ORACLES
            if all((oracle / case / "result.json").is_file() for case in CASES)
        ]
        if not self.oracles:
            self.skipTest("S-4 follow-up oracle T2-T6 is not present")

    def test_t2_to_t6_match_official_output_after_each_saved_turn(self) -> None:
        for oracle_label, oracle in self.oracles:
            for case in CASES:
                with self.subTest(oracle=oracle_label, case=case):
                    case_dir = oracle / case
                    result = json.loads((case_dir / "result.json").read_text(encoding="utf-8"))
                    self.assertEqual(result["api_version"], "9.0.11")
                    self.assertEqual(result["status"], "pass")
                    self.assertTrue(result["base_unchanged_after_case"])
                    self.assertEqual(sha256(case_dir / "before.xdw"), result["before_sha256"])

                    current = XdwReader(case_dir / "before.xdw")
                    for number, step in enumerate(result["steps"], start=1):
                        step_file = case_dir / step["file"]
                        official = XdwReader(step_file)
                        self.assertEqual(sha256(step_file), step["sha256"])
                        self.assertEqual(step["rotate"][0]["return"], 0)

                        writer = XdwWriter(current)
                        writer.rotate_page(0, step["rotate"][0]["degree"])
                        current = XdwReader(writer.to_bytes())

                        with self.subTest(step=number):
                            self.assertEqual(
                                current.current_generation.metadata,
                                official.current_generation.metadata,
                            )
                            self.assertEqual(current.pages[0].rotation, official.pages[0].rotation)
                            self.assertEqual(
                                [(a.position, a.size, a.subtype) for a in current.pages[0].annotations],
                                [(a.position, a.size, a.subtype) for a in official.pages[0].annotations],
                            )


class S4CallOrderOracleTest(unittest.TestCase):
    """Check V3b and the V3c/V3d/V3e call-order oracles from XDWAPI 9.0.11."""

    def setUp(self) -> None:
        if not (CALL_ORDER_ORACLE / "result.json").is_file():
            self.skipTest("V3b call-order oracle is not present")

    def test_v3b_prior_text_edit_allows_unread_target_rotation(self) -> None:
        case = CALL_ORDER_ORACLE
        result = json.loads((case / "result.json").read_text(encoding="utf-8"))
        manifest = json.loads((case / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(result["api_version"], "9.0.11")
        self.assertEqual(result["status"], "pass")
        self.assertEqual(manifest["status"], "pass")
        self.assertTrue(result["base_unchanged"])
        self.assertEqual(result["warmup"]["set_result"]["return"], 0)
        self.assertEqual(result["warmup"]["save_result"]["return"], 0)
        self.assertEqual(result["step"]["rotate"][0]["return"], 0)
        self.assertTrue(all(sha256(case / Path(item["path"]).name) == item["sha256"]
                            for item in manifest["files"]))

        calls = [item["function"] for item in result["calls"]]
        opens = [i for i, name in enumerate(calls) if name == "XDW_OpenDocumentHandleW"]
        rotate = calls.index("XDW_RotatePage")
        self.assertEqual(len(opens), 3)
        self.assertEqual(calls[opens[1] + 1:rotate], [])

        base = XdwReader(case / "before.xdw")
        official = XdwReader(case / "step1.xdw")
        writer = XdwWriter(base)
        writer.rotate_page(0, 90)
        actual = XdwReader(writer.to_bytes())
        self.assertEqual(actual.current_generation.metadata, official.current_generation.metadata)
        self.assertEqual(actual.pages[0].rotation, 90)
        self.assertEqual(
            [(a.position, a.size, a.subtype) for a in actual.pages[0].annotations],
            [(a.position, a.size, a.subtype) for a in official.pages[0].annotations],
        )

    def test_v3c_v3d_v3e_isolate_unrelated_document_prerequisites(self) -> None:
        for case_id, expected_status in (("V3c", "pass"), ("V3d", "pass"),
                                         ("V3e", "rotate_refused")):
            with self.subTest(case=case_id):
                case = CALL_ORDER_ORACLE.parent / case_id
                result = json.loads((case / "result.json").read_text(encoding="utf-8"))
                manifest = json.loads((case / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(result["api_version"], "9.0.11")
                self.assertEqual(result["status"], expected_status)
                self.assertEqual(manifest["status"], expected_status)
                self.assertTrue(result["base_unchanged"])
                self.assertTrue(all(sha256(case / Path(item["path"]).name) == item["sha256"]
                                    for item in manifest["files"]))

                calls = [item["function"] for item in result["calls"]]
                opens = [i for i, name in enumerate(calls) if name == "XDW_OpenDocumentHandleW"]
                rotate = calls.index("XDW_RotatePage")
                self.assertEqual(len(opens), 3)
                self.assertEqual(calls[opens[1] + 1:rotate], [])

                if expected_status == "pass":
                    self.assertEqual(result["step"]["rotate"][0]["return"], 0)
                    base = XdwReader(case / "before.xdw")
                    official = XdwReader(case / "step1.xdw")
                    writer = XdwWriter(base)
                    writer.rotate_page(0, 90)
                    actual = XdwReader(writer.to_bytes())
                    self.assertEqual(actual.pages[0].rotation, 90)
                    self.assertEqual(
                        [(a.position, a.size, a.subtype) for a in actual.pages[0].annotations],
                        [(a.position, a.size, a.subtype) for a in official.pages[0].annotations],
                    )
                    self.assertEqual(actual.pages[0].annotations[0].extract_text(),
                                     official.pages[0].annotations[0].extract_text())
                    if case_id == "V3c":
                        # XDWAPI leaves one non-deterministic padding byte between the
                        # UTF-16 string and dx array in this rotated text EMF.
                        self.assertEqual(self._appearance_emf(actual.pages[0].annotations[0]),
                                         self._appearance_emf(official.pages[0].annotations[0]))
                    else:
                        self.assertEqual(actual.current_generation.metadata,
                                         official.current_generation.metadata)
                else:
                    self.assertEqual(result["step"]["rotate"][0]["hex"], "0x80040004")
                    self.assertEqual(sha256(case / "before.xdw"), sha256(case / "step1.xdw"))
                    self.assertEqual(result["observed_after"]["page_1"]["nDegree"], 0)

    @staticmethod
    def _appearance_emf(annotation) -> bytes:
        raw = annotation.raw_metadata
        for _, _, record_start, record_end in ber_fields(raw):
            for tag, _, start, end in ber_fields(raw, record_start, record_end):
                if tag != b"\x87":
                    continue
                cache = {cache_tag: raw[cache_start:cache_end]
                         for cache_tag, _, cache_start, cache_end in ber_fields(raw, start, end)}
                emf = decompress_lzh(cache[b"\x86"], int.from_bytes(cache[b"\x81"], "big"))
                normalized = []
                for record in _records(emf):
                    record = bytearray(record)
                    if struct.unpack_from("<I", record)[0] == 84:
                        count, string_offset = struct.unpack_from("<II", record, 44)
                        dx_offset = struct.unpack_from("<I", record, 72)[0]
                        for offset in range(string_offset + 2 * count, dx_offset):
                            record[offset] = 0
                    normalized.append(bytes(record))
                return b"".join(normalized)
        raise AssertionError("annotation appearance cache is missing")


class S4SingleCallOracleTest(unittest.TestCase):
    """Verify which single read-only document API call primes page rotation."""

    def setUp(self) -> None:
        if not all((SINGLE_CALL_ORACLE / case / "result.json").is_file()
                   for case in ("control", "get_document", "get_page", "get_annotation")):
            self.skipTest("single-call XDWAPI oracle is not present")

    def test_single_read_only_api_call_primes_rotation_only_for_annotation_info(self) -> None:
        cases = {
            "control": ("rotate_refused", None),
            "get_document": ("rotate_refused", "XDW_GetDocumentInformation"),
            "get_page": ("rotate_refused", "XDW_GetPageInformation"),
            "get_annotation": ("pass", "XDW_GetAnnotationInformation"),
        }
        for case_id, (expected_status, warmup_function) in cases.items():
            with self.subTest(case=case_id):
                case = SINGLE_CALL_ORACLE / case_id
                result = json.loads((case / "result.json").read_text(encoding="utf-8"))
                manifest = json.loads((case / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(result["api_version"], "9.0.11")
                self.assertEqual(result["status"], expected_status)
                self.assertEqual(manifest["status"], expected_status)
                self.assertTrue(result["base_unchanged"])
                self.assertTrue(result["warmup"]["warmup_file_unchanged"])
                self.assertEqual(result["warmup"]["close_result"]["return"], 0)
                self.assertEqual(sha256(case / "before.xdw"), result["before_sha256"])
                self.assertTrue(all(
                    sha256(case / Path(item["path"]).name) == item["sha256"]
                    for item in manifest["files"]
                ))

                if warmup_function is None:
                    self.assertEqual(result["warmup"]["document_api_call"], "none")
                else:
                    self.assertEqual(result["warmup"]["function"], warmup_function)
                    self.assertEqual(result["warmup"]["return_code"], 0)

                calls = [item["function"] for item in result["calls"]]
                opens = [i for i, name in enumerate(calls) if name == "XDW_OpenDocumentHandleW"]
                self.assertEqual(len(opens), 3)  # warm-up, target update, post-save inspection
                expected_between = (["XDW_CloseDocumentHandle"] if warmup_function is None else
                                    [warmup_function, "XDW_CloseDocumentHandle"])
                self.assertEqual(calls[opens[0] + 1:opens[1]], expected_between)

                if expected_status == "pass":
                    self.assertEqual(result["step"]["rotate"][0]["return"], 0)
                    base = XdwReader(case / "before.xdw")
                    official = XdwReader(case / "step1.xdw")
                    writer = XdwWriter(base)
                    writer.rotate_page(0, 90)
                    actual = XdwReader(writer.to_bytes())
                    self.assertEqual(actual.pages[0].rotation, 90)
                    self.assertEqual(
                        [(a.position, a.size, a.subtype) for a in actual.pages[0].annotations],
                        [(a.position, a.size, a.subtype) for a in official.pages[0].annotations],
                    )
                    # XDWAPI's LZH-compressed cache differs by two bytes in this
                    # case, while the expanded drawing records match exactly.
                    self.assertEqual(
                        S4CallOrderOracleTest._appearance_emf(actual.pages[0].annotations[0]),
                        S4CallOrderOracleTest._appearance_emf(official.pages[0].annotations[0]),
                    )
                else:
                    self.assertEqual(result["step"]["rotate"][0]["hex"], "0x80040004")
                    self.assertEqual(sha256(case / "before.xdw"), sha256(case / "step1.xdw"))
                    self.assertEqual(result["observed_after"]["page_1"]["nDegree"], 0)
