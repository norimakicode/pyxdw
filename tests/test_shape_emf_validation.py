"""Malformed annotation EMFs must not leak low-level exceptions from writes."""

from __future__ import annotations

import struct
import unittest
from pathlib import Path
from types import SimpleNamespace

from pyxdw import XdwFormatError, XdwReader, XdwUnsupportedFeatureError, XdwVerificationError
from pyxdw.annotation_text import _fields, _join, _resize_shape_emf, rotate_annotation_group
from pyxdw.experimental import _validate_preserved_pages
from pyxdw.lzh import compress_lzh, decompress_lzh
from pyxdw.tlv import decode_field, encode_length, parse_sequence


ROOT = Path(__file__).resolve().parents[1]
import os as _os
TESTDATA = Path(_os.environ.get("PYXDW_TESTDATA", ROOT / "testdata"))
SAMPLES = TESTDATA / "annotation-appearance-api9"


def annotation_emf(path: Path, subtype: int) -> bytes:
    from pyxdw import XdwReader

    reader = XdwReader(path)
    annotation = next(a for a in reader.pages[0].annotations if a.subtype == subtype)
    group = annotation.raw_metadata
    top = parse_sequence(group, 0, len(group))
    content_field = top[1]
    content = group[content_field.offset:content_field.end_offset]
    outer = decode_field(content, 0, len(content))
    body = _fields(content[outer.value_offset:outer.end_offset])
    appearance = next(value for tag, value in body if tag == b"\x87")
    cache = dict(_fields(appearance))
    return decompress_lzh(cache[b"\x86"], int.from_bytes(cache[b"\x81"], "big"))


def replace_record(emf: bytes, record_type: int, transform) -> bytes:
    records = []
    offset = 0
    while offset < len(emf):
        kind, size = struct.unpack_from("<II", emf, offset)
        records.append(bytearray(emf[offset:offset + size]))
        offset += size
    matches = [record for record in records if struct.unpack_from("<I", record)[0] == record_type]
    if len(matches) != 1:
        raise AssertionError(f"expected one record of type {record_type}, got {len(matches)}")
    transform(matches[0])
    out = b"".join(records)
    header = next(record for record in records if struct.unpack_from("<I", record)[0] == 1)
    struct.pack_into("<II", header, 48, len(out), len(records))
    return b"".join(records)


class ShapeEmfValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        if not (SAMPLES / "V8.xdw").is_file() or not (SAMPLES / "V6.xdw").is_file():
            self.skipTest("shape appearance oracle fixtures are not present")

    def test_verified_rectangle_and_sticky_emfs_can_be_resized(self):
        rectangle = annotation_emf(SAMPLES / "V8.xdw", 61)
        sticky = annotation_emf(SAMPLES / "V6.xdw", 26)
        self.assertTrue(_resize_shape_emf(rectangle, "rectangle", 2200, 1400))
        self.assertTrue(_resize_shape_emf(sticky, "sticky", 2200, 1400))

    def test_malformed_rectangle_polygon_points_raise_format_error(self):
        rectangle = annotation_emf(SAMPLES / "V8.xdw", 61)
        truncated = replace_record(
            rectangle, 86, lambda record: struct.pack_into("<I", record, 24, 5)
        )
        with self.assertRaises(XdwFormatError):
            _resize_shape_emf(truncated, "rectangle", 2200, 1400)

    def test_unverified_rectangle_polygon_shape_is_refused(self):
        rectangle = annotation_emf(SAMPLES / "V8.xdw", 61)
        unsupported = replace_record(
            rectangle, 86, lambda record: struct.pack_into("<I", record, 24, 3)
        )
        with self.assertRaises(XdwUnsupportedFeatureError):
            _resize_shape_emf(unsupported, "rectangle", 2200, 1400)

    def test_page_rotation_path_rejects_malformed_shape_emf(self):
        raw = next(a.raw_metadata for a in XdwReader(
            SAMPLES / "V8.xdw").pages[0].annotations if a.subtype == 61)
        fields = parse_sequence(raw, 0, len(raw))
        group = [raw[field.offset:field.end_offset] for field in fields]
        content = group[1]
        outer = decode_field(content, 0, len(content))
        body = _fields(content[outer.value_offset:outer.end_offset])
        app_index = next(i for i, (tag, _) in enumerate(body) if tag == b"\x87")
        cache = _fields(body[app_index][1])
        cache_map = dict(cache)
        emf = decompress_lzh(cache_map[b"\x86"], int.from_bytes(cache_map[b"\x81"], "big"))
        malformed = replace_record(
            emf, 86, lambda record: struct.pack_into("<I", record, 24, 5)
        )
        packed = compress_lzh(malformed)
        unsigned = lambda value: value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")
        body[app_index][1] = _join([
            [tag, packed if tag == b"\x86" else unsigned(len(malformed)) if tag == b"\x81"
             else unsigned(len(packed)) if tag == b"\x89" else value]
            for tag, value in cache
        ])
        encoded_body = _join(body)
        group[1] = content[:1] + encode_length(len(encoded_body)) + encoded_body
        with self.assertRaises(XdwFormatError):
            rotate_annotation_group(group, 90, 29701, 20997)

    def test_short_shape_header_and_sticky_shadow_raise_format_error(self):
        rectangle = annotation_emf(SAMPLES / "V8.xdw", 61)
        short_header = replace_record(
            rectangle, 1,
            lambda record: (record.__delitem__(slice(80, None)), struct.pack_into("<I", record, 4, 80)),
        )
        with self.assertRaises(XdwFormatError):
            _resize_shape_emf(short_header, "rectangle", 2200, 1400)

        sticky = annotation_emf(SAMPLES / "V6.xdw", 26)
        short_shadow = replace_record(
            sticky, 76,
            lambda record: (record.__delitem__(slice(32, None)), struct.pack_into("<I", record, 4, 32)),
        )
        with self.assertRaises(XdwFormatError):
            _resize_shape_emf(short_shadow, "sticky", 2200, 1400)


class PreservedPageValidationTest(unittest.TestCase):
    def test_changed_page_count_is_a_verification_failure(self):
        with self.assertRaises(XdwVerificationError):
            _validate_preserved_pages([object()], SimpleNamespace(pages=[]))

    def test_changed_resource_payload_is_a_verification_failure(self):
        resource_a = SimpleNamespace(payload_bytes=b"before", declared_decoded_size=6, is_jpeg=False)
        resource_b = SimpleNamespace(payload_bytes=b"after!", declared_decoded_size=6, is_jpeg=False)
        before = SimpleNamespace(resources=(resource_a,), auxiliary_resources=())
        after = SimpleNamespace(resources=(resource_b,), auxiliary_resources=())
        with self.assertRaises(XdwVerificationError):
            _validate_preserved_pages([before], SimpleNamespace(pages=[after]))
