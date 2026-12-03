"""CLI behavior without confidential or external XDW fixtures."""

from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pyxdw import (
    XdwFormatError, XdwLimitError, XdwProtectedDocumentError,
    XdwUnsupportedLayoutError, XdwVerificationError,
)
from pyxdw.__main__ import _parser, _requested_page, _requested_pages, main


def _reader():
    page = SimpleNamespace(
        index=0, resource_types=(9, 2), width_mm=100.0, height_mm=200.0,
        pixel_width=800, pixel_height=1600, dpi=(200.0, 200.0), rotation=90,
        images=(), annotations=(), ocr_resources=(), thumbnail=None,
        mediabox=SimpleNamespace(width=200 / 25.4 * 72, height=100 / 25.4 * 72),
    )
    generation = SimpleNamespace(
        index=0, pages=(page,), directory=SimpleNamespace(offset=123),
        removed_resource_offsets=(),
    )
    return SimpleNamespace(
        format_version=10, page_count=1, generations=(generation,),
        metadata={"usrdef_処理フラグ": "未処理", "usrdef_発信者番号": "0123456789"},
        typed_metadata={"usrdef_処理フラグ": "未処理", "usrdef_発信者番号": "0123456789"},
    )


class CliTest(unittest.TestCase):
    def test_info_json_hides_properties_unless_requested(self):
        stdout = io.StringIO()
        with patch("pyxdw.__main__.XdwReader", return_value=_reader()), redirect_stdout(stdout):
            self.assertEqual(main(["info", "example.xdw", "--json"]), 0)
        data = json.loads(stdout.getvalue())
        self.assertNotIn("properties", data)
        self.assertNotIn("path", data)
        self.assertEqual(data["generations"][0]["pages"][0]["display_width_mm"], 200.0)
        self.assertEqual(data["generations"][0]["pages"][0]["pixel_width"], 800)

        stdout = io.StringIO()
        with patch("pyxdw.__main__.XdwReader", return_value=_reader()), redirect_stdout(stdout):
            self.assertEqual(main(["info", "example.xdw", "--json", "--properties"]), 0)
        self.assertEqual(json.loads(stdout.getvalue())["properties"]["typed"]["usrdef_発信者番号"], "0123456789")

    def test_inventory_continues_after_bad_file_and_hides_private_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "bad.xdw").touch()
            (Path(directory) / "fax_0123456789.xdw").touch()

            def reader(path):
                if Path(path).name == "bad.xdw":
                    raise XdwUnsupportedLayoutError("unknown\nlayout")
                return _reader()

            stdout = io.StringIO()
            with patch("pyxdw.__main__.XdwReader", side_effect=reader), redirect_stdout(stdout):
                self.assertEqual(main(["inventory", directory]), 1)
            self.assertNotIn("0123456789", stdout.getvalue())
            rows = list(csv.DictReader(io.StringIO(stdout.getvalue())))
            self.assertEqual([row["status"] for row in rows], ["unsupported", "ok"])
            self.assertEqual(rows[1]["pages"], "1")
            self.assertEqual(rows[1]["processing_flag"], "未処理")
            self.assertEqual([row["file_id"] for row in rows], ["1", "2"])
            self.assertEqual(rows[1]["path"], "")

            stdout = io.StringIO()
            with patch("pyxdw.__main__.XdwReader", side_effect=reader), redirect_stdout(stdout):
                self.assertEqual(main(["inventory", directory, "--include-private"]), 1)
            rows = list(csv.DictReader(io.StringIO(stdout.getvalue())))
            self.assertEqual(rows[1]["caller_number"], "0123456789")
            self.assertIn("fax_0123456789.xdw", rows[1]["path"])

    def test_expected_error_is_one_line_with_distinct_exit_code(self):
        cases = (
            (XdwUnsupportedLayoutError("unknown\nlayout"), 5, "unsupported"),
            (XdwFormatError("bad input"), 4, "format"),
            (XdwLimitError("too large", limit_name="max_metadata", limit=1), 6, "limit"),
            (XdwVerificationError("candidate changed"), 7, "verification"),
            (XdwProtectedDocumentError("encrypted"), 8, "protected"),
        )
        for error, code, kind in cases:
            with self.subTest(kind=kind):
                stderr = io.StringIO()
                with patch("pyxdw.__main__.XdwReader", side_effect=error), redirect_stderr(stderr):
                    self.assertEqual(main(["info", "example.xdw"]), code)
                self.assertEqual(len(stderr.getvalue().splitlines()), 1)
                self.assertTrue(stderr.getvalue().startswith(f"pyxdw: {kind}: "))
                self.assertNotIn("Traceback", stderr.getvalue())

    def test_one_based_page_options_keep_zero_based_syntax(self):
        parser = _parser()
        self.assertEqual(_requested_page(parser.parse_args(
            ["extract-page", "in.xdw", "out.xdw", "--page", "0"])), 0)
        self.assertEqual(_requested_page(parser.parse_args(
            ["extract-page", "in.xdw", "out.xdw", "--page-number", "1"])), 0)
        self.assertEqual(_requested_pages(parser.parse_args(
            ["select", "in.xdw", "out.xdw", "--pages", "0,2"])), (0, 2))
        self.assertEqual(_requested_pages(parser.parse_args(
            ["select", "in.xdw", "out.xdw", "--page-numbers", "1,3"])), (0, 2))

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "page.xdw"
            stdout = io.StringIO()
            with (patch("pyxdw.__main__.XdwReader", return_value=_reader()),
                  patch("pyxdw.__main__.extract_page_bytes", return_value=b"synthetic") as extract,
                  redirect_stdout(stdout)):
                self.assertEqual(main([
                    "extract-page", "in.xdw", str(output), "--page-number", "1"
                ]), 0)
            self.assertEqual(extract.call_args.args[1], 0)
            self.assertEqual(output.read_bytes(), b"synthetic")


if __name__ == "__main__":
    unittest.main()
