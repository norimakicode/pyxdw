"""Filesystem publication tests with synthetic bytes only."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pyxdw import XdwWriter
from pyxdw.__main__ import _extract, main
from pyxdw.output import atomic_write_bytes


class OutputSafetyTest(unittest.TestCase):
    def test_atomic_file_replaces_existing_only_on_success(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "result.xdw"
            target.write_bytes(b"old")
            with patch("pyxdw.output.os.replace", side_effect=OSError("commit failed")):
                with self.assertRaisesRegex(OSError, "commit failed"):
                    atomic_write_bytes(target, b"new")
            self.assertEqual(target.read_bytes(), b"old")
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()),
                             ["result.xdw"])
            atomic_write_bytes(target, b"new")
            self.assertEqual(target.read_bytes(), b"new")

    def test_atomic_file_refuses_symlink_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "original.xdw"
            link = Path(directory) / "link.xdw"
            target.write_bytes(b"original")
            link.symlink_to(target)
            with self.assertRaisesRegex(OSError, "symbolic link"):
                atomic_write_bytes(link, b"new")
            self.assertEqual(target.read_bytes(), b"original")
            self.assertTrue(link.is_symlink())

    def test_writer_path_uses_atomic_publication_but_stream_is_unchanged(self):
        writer = XdwWriter()
        with patch.object(XdwWriter, "to_bytes", return_value=b"candidate"):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "writer.xdw"
                path.write_bytes(b"old")
                with patch("pyxdw.output.os.replace", side_effect=OSError("commit failed")):
                    with self.assertRaisesRegex(OSError, "commit failed"):
                        writer.write(path)
                self.assertEqual(path.read_bytes(), b"old")
                writer.write(path)
                self.assertEqual(path.read_bytes(), b"candidate")
            stream = io.BytesIO()
            writer.write(stream)
            self.assertEqual(stream.getvalue(), b"candidate")

    def test_extract_failure_leaves_no_partial_directory(self):
        page = SimpleNamespace(
            main_image_bmp=None, main_image_tiff=b"synthetic-tiff",
            application_data=None, preview_bmp=None,
            extract_text=lambda extraction_mode: (_ for _ in ()).throw(OSError("decode failed")),
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "images"
            with self.assertRaisesRegex(OSError, "decode failed"):
                _extract(SimpleNamespace(pages=(page,)), output)
            self.assertFalse(output.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_existing_extract_directory_is_not_modified(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "images"
            output.mkdir()
            sentinel = output / "keep.txt"
            sentinel.write_text("keep")
            with self.assertRaises(FileExistsError):
                _extract(SimpleNamespace(pages=()), output)
            self.assertEqual(sentinel.read_text(), "keep")

    def test_split_publishes_all_parts_together_and_refuses_existing(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "split"
            reader = SimpleNamespace()
            with (patch("pyxdw.__main__.XdwReader", return_value=reader),
                  patch("pyxdw.__main__.split_pages_bytes", return_value=(b"a", b"b")),
                  redirect_stdout(io.StringIO())):
                self.assertEqual(main(["split", "source.xdw", str(output)]), 0)
            self.assertEqual((output / "page_001.xdw").read_bytes(), b"a")
            self.assertEqual((output / "page_002.xdw").read_bytes(), b"b")
            stderr = io.StringIO()
            with (patch("pyxdw.__main__.XdwReader", return_value=reader),
                  patch("pyxdw.__main__.split_pages_bytes", return_value=(b"new",)),
                  redirect_stderr(stderr)):
                self.assertEqual(main(["split", "source.xdw", str(output)]), 3)
            self.assertEqual((output / "page_001.xdw").read_bytes(), b"a")
            self.assertEqual(len(stderr.getvalue().splitlines()), 1)

    def test_split_write_failure_discards_staged_parts(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "split"
            original_write = Path.write_bytes

            def fail_second(path, data):
                if path.name == "page_002.xdw":
                    raise OSError("disk full")
                return original_write(path, data)

            stderr = io.StringIO()
            with (patch("pyxdw.__main__.XdwReader", return_value=SimpleNamespace()),
                  patch("pyxdw.__main__.split_pages_bytes", return_value=(b"a", b"b")),
                  patch.object(Path, "write_bytes", fail_second),
                  redirect_stderr(stderr)):
                self.assertEqual(main(["split", "source.xdw", str(output)]), 3)
            self.assertFalse(output.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])
            self.assertIn("disk full", stderr.getvalue())

    def test_cli_same_input_and_output_is_built_before_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "document.xdw"
            path.write_bytes(b"old")

            def build(source):
                self.assertEqual(Path(source).read_bytes(), b"old")
                return b"new"

            with (patch("pyxdw.__main__.compact_document_bytes", side_effect=build),
                  redirect_stdout(io.StringIO())):
                self.assertEqual(main(["compact", str(path), str(path)]), 0)
            self.assertEqual(path.read_bytes(), b"new")


if __name__ == "__main__":
    unittest.main()
