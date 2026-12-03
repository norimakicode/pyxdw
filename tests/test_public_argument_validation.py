"""Public writer argument errors stay within the documented exception types."""

from pathlib import Path
import unittest

from pyxdw import (
    XdwError,
    XdwIndexError,
    XdwReader,
    XdwUnsupportedFeatureError,
    XdwWriter,
)


ROOT = Path(__file__).resolve().parents[1]
import os as _os
TESTDATA = Path(_os.environ.get("PYXDW_TESTDATA", ROOT / "testdata"))
SOURCE = TESTDATA / "annotation-add-api9" / "N1.xdw"
MAX_SHAPE_SIZE = 277431


class PublicArgumentValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SOURCE.is_file():
            raise unittest.SkipTest("argument validation fixture is not present")
        cls.reader = XdwReader(SOURCE)

    def test_out_of_range_page_and_annotation_indices_raise_compatibility_error(self):
        with self.assertRaises(XdwIndexError):
            XdwWriter(self.reader).add_rectangle(-1, 1000, 1000)
        with self.assertRaises(XdwIndexError):
            XdwWriter(self.reader).rotate_page(self.reader.page_count, 90)
        with self.assertRaises(XdwIndexError):
            XdwWriter(self.reader).remove_annotation(0, 32765)
        with self.assertRaises(XdwIndexError):
            XdwWriter(self.reader).set_annotation_text(0, -1, "x")
        with self.assertRaises(XdwIndexError):
            XdwWriter(self.reader).select_pages([self.reader.page_count])
        with self.assertRaises(TypeError):
            XdwWriter(self.reader).remove_annotation(0, True)

    def test_index_error_remains_catchable_as_index_error_and_value_error(self):
        self.assertTrue(issubclass(XdwIndexError, IndexError))
        self.assertTrue(issubclass(XdwIndexError, ValueError))
        self.assertFalse(issubclass(XdwIndexError, XdwError))
        with self.assertRaises(IndexError):
            XdwWriter(self.reader).rotate_page(self.reader.page_count, 90)
        with self.assertRaises(ValueError):
            XdwWriter(self.reader).rotate_page(self.reader.page_count, 90)

    def test_oversized_insert_index_clamps_and_invalid_removal_uses_compatibility_error(self):
        writer = XdwWriter(self.reader)
        writer.insert_page(self.reader.pages[0], 2**63)
        self.assertEqual(writer.page_count, self.reader.page_count + 1)
        writer.to_bytes()
        with self.assertRaises(XdwIndexError):
            XdwWriter(self.reader).remove_page(2**63)

    def test_text_and_font_size_bad_values_are_normalized(self):
        for method in (
            lambda w: w.add_text_annotation(0, 1000, 1000, None),
            lambda w: w.set_annotation_text(0, 0, True),
        ):
            with self.subTest(method=method), self.assertRaises(TypeError):
                method(XdwWriter(self.reader))
        with self.assertRaises(ValueError):
            XdwWriter(self.reader).add_text_annotation(
                0, 1000, 1000, "x", font_size=1e308
            )
        with self.assertRaises(TypeError):
            XdwWriter(self.reader).add_text_annotation(
                0, 1000, 1000, "x", font_size=True
            )

    def test_boolean_coordinates_and_colors_are_not_treated_as_integers(self):
        for method in (
            lambda w: w.add_text_annotation(0, True, 1000, "x"),
            lambda w: w.add_sticky_note(0, 1000, True),
            lambda w: w.add_rectangle(0, True, 1000),
            lambda w: w.move_annotation(0, 0, True, 1000),
        ):
            with self.subTest(method=method), self.assertRaises(TypeError):
                method(XdwWriter(self.reader))
        with self.assertRaises(ValueError):
            XdwWriter(self.reader).add_rectangle(0, 1000, 1000, fill=True)

    def test_coordinates_must_fit_signed_32_bit_fields(self):
        for coordinate in (2**31, 2**63):
            with self.subTest(coordinate=coordinate), self.assertRaises(ValueError):
                XdwWriter(self.reader).add_text_annotation(
                    0, coordinate, 1000, "x"
                )
        writer = XdwWriter(self.reader)
        writer.add_text_annotation(0, -(2**31), 1000, "x")
        writer.to_bytes()

    def test_shape_size_limit_is_checked_before_emf_packing(self):
        for method_name in ("add_rectangle", "add_sticky_note"):
            with self.subTest(method=method_name, boundary="max"):
                writer = XdwWriter(self.reader)
                getattr(writer, method_name)(0, 1000, 1000, size=(MAX_SHAPE_SIZE, 2540))
                writer.to_bytes()
            with self.subTest(method=method_name, boundary="max+1"):
                writer = XdwWriter(self.reader)
                with self.assertRaises(ValueError):
                    getattr(writer, method_name)(
                        0, 1000, 1000, size=(MAX_SHAPE_SIZE + 1, 2540)
                    )
            with self.subTest(method=method_name, boundary="int32"):
                writer = XdwWriter(self.reader)
                with self.assertRaises(ValueError):
                    getattr(writer, method_name)(
                        0, 1000, 1000, size=(2**31 - 1, 2540)
                    )

    def test_unsupported_existing_shape_size_has_feature_exception(self):
        from pyxdw.annotation_text import _validate_shape_size

        with self.assertRaises(XdwUnsupportedFeatureError):
            _validate_shape_size(
                MAX_SHAPE_SIZE + 1, 2540, existing_document=True
            )


if __name__ == "__main__":
    unittest.main()
