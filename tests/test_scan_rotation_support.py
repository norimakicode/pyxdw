"""Synthetic checks for the scanned-page rotation eligibility gate."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from pyxdw import ROTATION_UNSUPPORTED, ROTATION_VERIFIED, XdwPage


_ANCHOR = bytes.fromhex("9f8f51030200c8")


def _scan_page(kind: int, kind4: bytes) -> XdwPage:
    resources = tuple(SimpleNamespace(resource_type=value, is_jpeg=False)
                      for value in (kind, 2))
    page = XdwPage(
        index=0, generation_index=0, resources=resources, rotation=90,
        _metadata_records=(b"kind2", b"kind3", kind4),
    )
    page.__dict__["annotations"] = ()
    return page


class ScanRotationSupportTest(unittest.TestCase):
    def test_only_unique_observed_anchor_is_labeled_verified(self):
        for kind in (8, 9):
            for kind4, expected in (
                (b"prefix" + _ANCHOR + b"suffix", ROTATION_VERIFIED),
                (b"different fax layout", ROTATION_UNSUPPORTED),
                (_ANCHOR + b"middle" + _ANCHOR, ROTATION_UNSUPPORTED),
            ):
                with self.subTest(kind=kind, expected=expected, count=kind4.count(_ANCHOR)):
                    self.assertEqual(_scan_page(kind, kind4).rotation_support, expected)


if __name__ == "__main__":
    unittest.main()
