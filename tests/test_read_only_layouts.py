"""Synthetic offline checks for read-only WMF (1+7 / 1+JPEG*+7) and JPEG*+7 layouts."""

from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import struct
import tempfile
import unittest

from pyxdw import (
    IMAGE_PIXELS,
    IMAGE_PREVIEW,
    ROTATION_UNSUPPORTED,
    XdwReader,
    XdwUnsupportedFeatureError,
    XdwUnsupportedLayoutError,
    XdwWriter,
    compact_document_bytes,
    delete_pages_bytes,
    extract_page_bytes,
    merge_documents_bytes,
    rotate_page_bytes,
    select_pages_bytes,
    split_document_bytes,
    split_pages_bytes,
)
from pyxdw.__main__ import main as cli_main
from pyxdw.experimental import _is_read_only_page_layout
from pyxdw.lzh import compress_lzh
from pyxdw.tlv import encode_field


def _u_be(value: int) -> bytes:
    return value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")


def _minimal_wmf() -> bytes:
    # Minimal Windows 3.0 memory WMF (mtType=1, mtHeaderSize=9, mtVersion=0x0300,
    # mtSize=12 words -> 24 bytes, mtNoObjects=0, mtMaxRecord=3, mtNoParameters=0)
    # followed by EOF record (size=3 words, func=0x0000).
    return struct.pack("<HHHIIIH", 1, 9, 0x0300, 12, 0, 3, 0) + struct.pack("<IH", 3, 0)


def _minimal_emf() -> bytes:
    # Minimal valid 88-byte EMR_HEADER + 20-byte EMR_EOF.
    header = bytearray(88)
    struct.pack_into("<II", header, 0, 1, 88)
    struct.pack_into("<4i", header, 24, 0, 0, 21000, 29700)
    header[40:44] = b" EMF"
    struct.pack_into("<II", header, 48, 108, 2)
    eof = struct.pack("<IIIII", 14, 20, 0, 16, 20)
    return bytes(header) + eof


def _minimal_jpeg(tag: bytes = b"TEST") -> bytes:
    return b"\xff\xd8\xff\xe0\x00\x08" + tag + b"\x00\x00\xff\xd9"


def _resource_envelope(res_id: int, payload: bytes) -> bytes:
    return encode_field(0x64, encode_field(0x81, res_id.to_bytes(4, "big")) + encode_field(0x82, payload))


def _wmf_resource(res_id: int, wmf: bytes | None = None, *, width_001mm: int = 42000, height_001mm: int = 29700) -> bytes:
    raw = _minimal_wmf() if wmf is None else wmf
    packed = compress_lzh(raw)
    payload = (
        encode_field(0x80, b"\x01")
        + encode_field(0x81, _u_be(len(raw)))
        + encode_field(0x83, b"\x08")
        + encode_field(0x84, _u_be(width_001mm))
        + encode_field(0x85, _u_be(height_001mm))
        + encode_field(0x86, packed)
    )
    return _resource_envelope(res_id, payload)


def _emf_resource(res_id: int, *, width_001mm: int = 29700, height_001mm: int = 21000) -> bytes:
    raw = _minimal_emf()
    packed = compress_lzh(raw)
    payload = (
        encode_field(0x80, b"\x04")
        + encode_field(0x81, _u_be(len(raw)))
        + encode_field(0x84, _u_be(width_001mm))
        + encode_field(0x85, _u_be(height_001mm))
        + encode_field(0x86, packed)
    )
    return _resource_envelope(res_id, payload)


def _jpeg_resource(res_id: int, *, width: int = 32, height: int = 24, tag: bytes = b"JPG1") -> bytes:
    jpg = _minimal_jpeg(tag)
    payload = struct.pack("<IIII", 16 + len(jpg), 0, width, height) + jpg
    return _resource_envelope(res_id, payload)


def _type7_preview_resource(
    res_id: int,
    *,
    width: int = 4,
    height: int = 4,
    width_001mm: int = 21000,
    height_001mm: int = 29700,
    corrupt_dib: bool = False,
) -> bytes:
    stride = ((width * 24 + 31) // 32) * 4
    pixels = bytes(stride * height)
    compressed = compress_lzh(pixels)
    header = struct.pack(
        "<IiiHHIIiiII",
        40,
        width,
        height,
        1,
        24,
        0,
        len(pixels),
        0,
        0,
        0,
        0,
    )
    if corrupt_dib:
        dib = b"not-a-dib"
    else:
        dib = header + struct.pack("<IIII", 1, len(compressed), len(pixels), height) + compressed
    payload = (
        encode_field(0x80, b"\x07")
        + encode_field(0x81, _u_be(40))
        + encode_field(0x84, _u_be(width_001mm))
        + encode_field(0x85, _u_be(height_001mm))
        + encode_field(0x86, dib)
    )
    return _resource_envelope(res_id, payload)


def _resource_ref_field(index: int, payload_size: int) -> bytes:
    return encode_field(
        0xC7,
        encode_field(0x81, _u_be(index)) + encode_field(0x82, _u_be(payload_size)),
    )


def _build_xdw(
    page_resource_envelopes: list[list[bytes]],
    *,
    inline_emf_pages: set[int] | None = None,
    inline_wmf_pages: dict[int, tuple[int, int, bytes | None]] | None = None,
) -> bytes:
    header = encode_field(
        0x60,
        encode_field(0x82, b"\x07")
        + encode_field(0x80, b"\x00\xC0\x13")
        + encode_field(0x83, b"\x01\x0D\x0A\x01"),
    )
    body = bytearray(header)
    offsets: list[int] = []
    payload_sizes: list[int] = []
    page_ref_indices: list[list[int]] = []

    for envelopes in page_resource_envelopes:
        indices: list[int] = []
        for env in envelopes:
            indices.append(len(offsets))
            offsets.append(len(body))
            # Extract inner 0x82 payload length for metadata reference validation.
            from pyxdw.tlv import decode_field, parse_sequence
            outer = decode_field(env, 0, len(env))
            children = {f.tag: f for f in parse_sequence(env, outer.value_offset, outer.end_offset)}
            payload_sizes.append(children[0x82].length)
            body.extend(env)
        page_ref_indices.append(indices)

    prefix = [
        encode_field(0x62, b"\x80\x01\x01\x62\x02\x13\x00"),
        encode_field(0x62, b"\x80\x01\x01\x62\x02\x13\x02"),
    ]
    inline_pages = inline_emf_pages or set()
    inline_wmfs = inline_wmf_pages or {}
    blocks: list[bytes] = []
    for page_idx, indices in enumerate(page_ref_indices):
        ref_bytes = b"".join(_resource_ref_field(idx, payload_sizes[idx]) for idx in indices)
        inline_bytes = b""
        if page_idx in inline_pages:
            raw_emf = _minimal_emf()
            inline_bytes = encode_field(
                0x87,
                encode_field(0x80, b"\x04")
                + encode_field(0x81, _u_be(len(raw_emf)))
                + encode_field(0x84, _u_be(21000))
                + encode_field(0x85, _u_be(29700))
                + encode_field(0x86, compress_lzh(raw_emf)),
            )
        elif page_idx in inline_wmfs:
            w_mm, h_mm, custom_wmf = inline_wmfs[page_idx]
            raw_wmf = _minimal_wmf() if custom_wmf is None else custom_wmf
            inline_bytes = encode_field(
                0x87,
                encode_field(0x80, b"\x01")
                + encode_field(0x81, _u_be(len(raw_wmf)))
                + encode_field(0x83, b"\x08")
                + encode_field(0x84, _u_be(w_mm))
                + encode_field(0x85, _u_be(h_mm))
                + encode_field(0x86, compress_lzh(raw_wmf)),
            )
        blocks.extend(
            (
                encode_field(0x62, b"\x80\x01\x02\x62\x02\x13\x01"),
                encode_field(0x62, b"\x80\x01\x03\x62\x02\x13\x02"),
                encode_field(0x62, b"\x80\x01\x04\x62\x02\x13\x03" + inline_bytes + ref_bytes),
            )
        )
    trailer = [
        encode_field(0x62, b"\x80\x01\x01\x62\x02\x13\x04"),
        encode_field(0x62, b"\x80\x01\x01\x62\x02\x13\x06"),
        encode_field(0x62, b"\x80\x01\x01\x62\x02\x13\x05"),
    ]
    metadata = b"".join((*prefix, *blocks, *trailer))
    packed_meta = compress_lzh(metadata)
    tag63 = encode_field(0x63, packed_meta)
    body.extend(tag63)

    offset_blob = struct.pack(f"<{len(offsets)}I", *offsets)
    dir_base = (
        encode_field(0x80, _u_be(len(offsets)))
        + encode_field(0x81, offset_blob)
        + encode_field(0x83, _u_be(len(metadata)))
        + encode_field(0x84, _u_be(len(packed_meta)))
    )
    self_len = len(dir_base) + 6  # tag 0x86 + len 0x04 + 4-byte LE self length
    directory = encode_field(0x68, dir_base + encode_field(0x86, self_len.to_bytes(4, "little")))
    body.extend(directory)
    return bytes(body)


class ReadOnlyLayoutsTest(unittest.TestCase):
    def test_wmf_single_and_with_jpegs_read_and_extract(self) -> None:
        doc = _build_xdw(
            [
                [_wmf_resource(1, width_001mm=42000, height_001mm=29700), _type7_preview_resource(2, width_001mm=42000, height_001mm=29700)],
                [
                    _wmf_resource(3, width_001mm=42000, height_001mm=29700),
                    _jpeg_resource(4, tag=b"JPG1"),
                    _jpeg_resource(5, tag=b"JPG2"),
                    _type7_preview_resource(6, width_001mm=42000, height_001mm=29700),
                ],
            ]
        )
        reader = XdwReader(doc)
        self.assertEqual(reader.page_count, 2)
        self.assertEqual(reader.pages[0].resource_types, (1, 7))
        self.assertEqual(reader.pages[1].resource_types, (1, "JPEG", "JPEG", 7))
        self.assertEqual((reader.pages[0].width_mm, reader.pages[0].height_mm), (420.0, 297.0))
        self.assertEqual(len(reader.pages[0].images), 0)
        self.assertEqual(len(reader.pages[1].images), 2)
        self.assertEqual([img.format for img in reader.pages[1].images], ["JPEG", "JPEG"])
        for page in reader.pages:
            self.assertEqual(page.rotation_support, ROTATION_UNSUPPORTED)
            self.assertEqual(page.image_status, IMAGE_PREVIEW)
            self.assertIsNone(page.application_data)
            self.assertIsNone(page.main_image_bmp)
            self.assertIsNotNone(page.thumbnail)
            self.assertTrue((page.preview_bmp or b"").startswith(b"BM"))
            self.assertEqual(page.extract_text(), "")

        with tempfile.TemporaryDirectory() as tmp:
            xdw_path = Path(tmp) / "wmf_sample.xdw"
            xdw_path.write_bytes(doc)
            out_info = StringIO()
            with redirect_stdout(out_info):
                self.assertEqual(cli_main(["info", str(xdw_path), "--json"]), 0)
            payload = json.loads(out_info.getvalue())
            self.assertEqual(payload["page_count"], 2)
            self.assertEqual(payload["generations"][0]["pages"][1]["embedded_images"], 2)

            out_inv = StringIO()
            with redirect_stdout(out_inv):
                self.assertEqual(cli_main(["inventory", tmp]), 0)
            self.assertIn(",ok,,7,2,1,", out_inv.getvalue())

            extract_dir = Path(tmp) / "extracted"
            with redirect_stdout(StringIO()):
                self.assertEqual(cli_main(["extract", str(xdw_path), str(extract_dir)]), 0)
            self.assertEqual(len(list(extract_dir.rglob("*.jpg"))), 2)
            self.assertEqual(len(list(extract_dir.rglob("*.bmp"))), 2)
            self.assertEqual(len(list(extract_dir.rglob("*.emf"))), 0)

    def test_mixed_emf_and_wmf_document_reads_and_extracts(self) -> None:
        doc = _build_xdw(
            [
                [_emf_resource(1), _jpeg_resource(2, tag=b"EMF1"), _type7_preview_resource(3, width_001mm=29700, height_001mm=21000)],
                [_wmf_resource(4, width_001mm=29700, height_001mm=21000), _jpeg_resource(5, tag=b"WMF1"), _type7_preview_resource(6, width_001mm=29700, height_001mm=21000)],
            ]
        )
        reader = XdwReader(doc)
        self.assertEqual(reader.page_count, 2)
        self.assertEqual(reader.pages[0].resource_types, (4, "JPEG", 7))
        self.assertEqual(reader.pages[1].resource_types, (1, "JPEG", 7))
        self.assertEqual(reader.pages[0].image_status, IMAGE_PIXELS)
        self.assertIsNotNone(reader.pages[0].application_data)
        self.assertEqual(reader.pages[1].image_status, IMAGE_PREVIEW)
        self.assertIsNone(reader.pages[1].application_data)
        self.assertEqual(len(reader.pages[0].images), 1)
        self.assertEqual(len(reader.pages[1].images), 1)

    def test_multi_jpeg_without_vector_layer_reads_and_extracts(self) -> None:
        doc = _build_xdw(
            [
                [
                    _jpeg_resource(1, tag=b"IMG1"),
                    _jpeg_resource(2, tag=b"IMG2"),
                    _type7_preview_resource(3, width_001mm=21000, height_001mm=29700),
                ],
            ]
        )
        reader = XdwReader(doc)
        self.assertEqual(reader.page_count, 1)
        page = reader.pages[0]
        self.assertEqual(page.resource_types, ("JPEG", "JPEG", 7))
        self.assertEqual((page.width_mm, page.height_mm), (210.0, 297.0))
        self.assertAlmostEqual(page.mediabox.width, 210.0 / 25.4 * 72, places=3)
        self.assertEqual(len(page.images), 2)
        self.assertEqual([img.format for img in page.images], ["JPEG", "JPEG"])
        self.assertIsNone(page.main_image_bmp)
        self.assertIsNone(page.application_data)
        self.assertIsNotNone(page.thumbnail)
        self.assertTrue((page.preview_bmp or b"").startswith(b"BM"))
        self.assertEqual(page.image_status, IMAGE_PREVIEW)
        self.assertEqual(page.rotation_support, ROTATION_UNSUPPORTED)

        with tempfile.TemporaryDirectory() as tmp:
            xdw_path = Path(tmp) / "multi_jpeg.xdw"
            xdw_path.write_bytes(doc)
            extract_dir = Path(tmp) / "out"
            with redirect_stdout(StringIO()):
                self.assertEqual(cli_main(["extract", str(xdw_path), str(extract_dir)]), 0)
            self.assertEqual(len(list(extract_dir.rglob("*.jpg"))), 2)
            self.assertEqual(len(list(extract_dir.rglob("*.bmp"))), 1)

    def test_invalid_wmf_or_invalid_type7_preview_is_rejected(self) -> None:
        bad_wmf = _build_xdw([[_wmf_resource(1, wmf=b"NOT_A_WMF_PAYLOAD_0000"), _type7_preview_resource(2)]])
        with self.assertRaises(XdwUnsupportedLayoutError):
            XdwReader(bad_wmf)

        bad_preview = _build_xdw([[_jpeg_resource(1), _jpeg_resource(2), _type7_preview_resource(3, corrupt_dib=True)]])
        with self.assertRaises(XdwUnsupportedLayoutError):
            XdwReader(bad_preview)

    def test_read_only_layouts_fail_closed_on_all_write_and_rotate_paths(self) -> None:
        docs = {
            "wmf": _build_xdw([[_wmf_resource(1), _type7_preview_resource(2)]]),
            "mixed_emf_wmf": _build_xdw(
                [
                    [_emf_resource(1), _type7_preview_resource(2)],
                    [_wmf_resource(3), _jpeg_resource(4), _type7_preview_resource(5)],
                ]
            ),
            "multi_jpeg": _build_xdw([[_jpeg_resource(1), _jpeg_resource(2), _type7_preview_resource(3)]]),
        }
        for label, raw in docs.items():
            reader = XdwReader(raw)
            for op_name, call in (
                ("select_pages_bytes", lambda r=reader: select_pages_bytes(r, [0])),
                ("delete_pages_bytes_empty", lambda r=reader: delete_pages_bytes(r, [])),
                ("extract_page_bytes", lambda r=reader: extract_page_bytes(r, 0)),
                ("compact_document_bytes", lambda r=reader: compact_document_bytes(r)),
                ("merge_documents_bytes", lambda r=reader: merge_documents_bytes([r])),
                ("rotate_page_bytes", lambda r=reader: rotate_page_bytes(r, 0, 90)),
                ("split_pages_bytes", lambda r=reader: split_pages_bytes(r)),
                ("split_document_bytes", lambda r=reader: split_document_bytes(r, [[0]])),
                ("writer_to_bytes_compact", lambda r=reader: XdwWriter(r).to_bytes(compact=True)),
                ("writer_to_bytes_nocompact", lambda r=reader: XdwWriter(r).to_bytes(compact=False)),
                ("writer_add_metadata", lambda r=reader: XdwWriter(r).add_metadata({"/Title": "Blocked"})),
            ):
                with self.subTest(doc=label, op=op_name):
                    with self.assertRaises(XdwUnsupportedFeatureError):
                        call()

    def test_inline_emf_with_type7_or_jpegs_keeps_preview_and_is_not_read_only(self) -> None:
        doc = _build_xdw(
            [
                [_type7_preview_resource(1)],
                [_jpeg_resource(2, tag=b"INL1"), _type7_preview_resource(3)],
            ],
            inline_emf_pages={0, 1},
        )
        reader = XdwReader(doc)
        self.assertEqual(reader.pages[0].resource_types, (7,))
        self.assertEqual(reader.pages[1].resource_types, ("JPEG", 7))
        for page in reader.pages:
            self.assertIsNotNone(page.application_data)
            self.assertIsNone(page.main_image_bmp)
            self.assertIsNotNone(page.thumbnail)
            self.assertTrue((page.preview_bmp or b"").startswith(b"BM"))
            self.assertFalse(_is_read_only_page_layout(page))

    def test_inline_wmf_uses_exact_page_size_and_fails_closed_on_writes(self) -> None:
        # Inline WMF in tag 0x87 carries exact A4 dimensions while the type-7
        # preview has slightly rounded thumbnail dimensions.
        doc = _build_xdw(
            [
                [
                    _jpeg_resource(1, tag=b"IW1 "),
                    _jpeg_resource(2, tag=b"IW2 "),
                    _type7_preview_resource(3, width_001mm=21138, height_001mm=29674),
                ],
            ],
            inline_wmf_pages={0: (21000, 29700, None)},
        )
        reader = XdwReader(doc)
        page = reader.pages[0]
        self.assertIsNotNone(page._inline_content)
        self.assertEqual(page._inline_content.resource_type, 1)
        self.assertEqual((page.width_mm, page.height_mm), (210.0, 297.0))
        self.assertEqual(len(page.images), 2)
        self.assertIsNone(page.application_data)
        self.assertIsNone(page.main_image_bmp)
        self.assertIsNotNone(page.thumbnail)
        self.assertTrue((page.preview_bmp or b"").startswith(b"BM"))
        self.assertEqual(page.image_status, IMAGE_PREVIEW)
        self.assertEqual(page.rotation_support, ROTATION_UNSUPPORTED)
        self.assertTrue(_is_read_only_page_layout(page))
        for call in (
            lambda: select_pages_bytes(reader, [0]),
            lambda: compact_document_bytes(reader),
            lambda: rotate_page_bytes(reader, 0, 90),
            lambda: XdwWriter(reader).to_bytes(compact=False),
        ):
            with self.assertRaises(XdwUnsupportedFeatureError):
                call()

        bad_inline_wmf = _build_xdw(
            [[_jpeg_resource(1), _type7_preview_resource(2)]],
            inline_wmf_pages={0: (21000, 29700, b"NOT_WMF_DATA_00000000")},
        )
        with self.assertRaises(XdwUnsupportedLayoutError):
            XdwReader(bad_inline_wmf)


if __name__ == "__main__":
    unittest.main()
