"""Fax image CLI tests; all image inputs are generated in memory."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pyxdw.__main__ import _extract, main
from pyxdw.errors import XdwUnsupportedFeatureError


def _page(tiff: bytes, rotation: int = 90, kind: int = 9):
    return SimpleNamespace(
        resource_types=(kind, 2), main_image_bmp=None, main_image_tiff=tiff,
        application_data=None, preview_bmp=None, dpi=(100.0, 200.0),
        rotation=rotation, images=(), extract_text=lambda extraction_mode: "",
    )


class ExtractFaxTest(unittest.TestCase):
    def test_default_extract_keeps_original_tiff_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "images"
            self.assertEqual(_extract(SimpleNamespace(pages=(_page(b"raw-tiff"),)), output), 1)
            self.assertEqual((output / "page_001.tif").read_bytes(), b"raw-tiff")
            self.assertFalse((output / "page_001.png").exists())

    def test_unsupported_page_preflight_does_not_create_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "images"
            reader = SimpleNamespace(pages=(_page(b"fax"), _page(b"bitmap", kind=7)))
            with self.assertRaisesRegex(XdwUnsupportedFeatureError, "page 2"):
                _extract(reader, output, apply_rotation=True)
            self.assertFalse(output.exists())

    def test_missing_pillow_is_a_one_line_unsupported_error(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "images"
            with (patch("pyxdw.__main__.XdwReader", return_value=SimpleNamespace(
                    pages=(_page(b"fax"),))),
                  patch.dict(sys.modules, {"PIL": None}),
                  patch("sys.stderr", new_callable=io.StringIO) as stderr):
                code = main(["extract", "fake.xdw", str(output), "--apply-rotation"])
            self.assertEqual(code, 5)
            self.assertEqual(len(stderr.getvalue().splitlines()), 1)
            self.assertIn("install pyxdw[image]", stderr.getvalue())
            self.assertFalse(output.exists())

    def test_g3_g4_pixels_and_dpi_follow_clockwise_rotation(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow needed for pixel-level image check")
        source = Image.new("1", (5, 3), 255)
        for point in ((0, 0), (1, 2), (4, 1)):
            source.putpixel(point, 0)
        raw = io.BytesIO()
        source.save(raw, format="TIFF", compression="group4", dpi=(100, 200))
        transpose = {
            0: None,
            90: Image.Transpose.ROTATE_270,
            180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_90,
        }
        with tempfile.TemporaryDirectory() as directory:
            for kind in (8, 9):
                for angle in transpose:
                    with self.subTest(kind=kind, angle=angle):
                        output = Path(directory) / f"{kind}_{angle}"
                        page = _page(raw.getvalue(), rotation=angle, kind=kind)
                        self.assertEqual(_extract(SimpleNamespace(pages=(page,)), output,
                                                  apply_rotation=True), 1)
                        self.assertFalse((output / "page_001.tif").exists())
                        with Image.open(output / "page_001.png") as actual:
                            actual.load()
                            expected = source.transpose(transpose[angle]) if angle else source
                            self.assertEqual(actual.mode, "1")
                            self.assertEqual(actual.size, expected.size)
                            self.assertEqual(actual.tobytes(), expected.tobytes())
                            dpi = (200, 100) if angle in {90, 270} else (100, 200)
                            for measured, target in zip(actual.info["dpi"], dpi):
                                self.assertAlmostEqual(measured, target, delta=0.02)


if __name__ == "__main__":
    unittest.main()
