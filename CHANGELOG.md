# Changelog

## 0.6.0

- Read-only support for legacy Windows 3.0 WMF pages (`1+7`, `1+JPEG*+7`,
  inline WMF `tag 0x87`, including documents mixing EMF type 4 and WMF type 1)
  and multi-JPEG pages without a vector layer (`JPEG*+7` with a type-7 DIB
  preview). Metadata inspection, `inventory`, preview BMP extraction, and
  embedded JPEG extraction are supported; editing, compacting, and rotation on
  documents containing these layouts remain fail-closed
  (`XdwUnsupportedFeatureError`).
- Close remaining audit S-2 gaps: missing annotation appearance cache tags
  (`0x86`, `0x81`, `0x87`) now raise `XdwFormatError` instead of raw
  `KeyError`/`ValueError`, and `XdwPage.rotation_support` treats corrupt or
  incomplete appearances as `ROTATION_UNSUPPORTED` while preserving
  `XdwLimitError`.
- Optimize pure-Python LZH match decoding with slice/run-length
  `bytearray.extend` and constant-tree block fast paths, fixing slow decode
  limit stops on Linux / Python 3.11.
- Sync `pyxdw.__version__` with `pyproject.toml` and add a regression check.
- Add Linux GitHub Actions CI covering Python 3.10–3.13 in normal and `-O`
  modes.

## 0.5.0

First tagged public release.

### Compatibility changes

- Out-of-range page and annotation indices, including `remove_page(-1)`, now raise `XdwIndexError`, which inherits from both `IndexError` and `ValueError`.

### Changes

- Normalize writer argument errors before editing: wrong types raise `TypeError`,
  and out-of-range page or annotation indices raise the public `XdwIndexError`,
  which inherits from both `IndexError` and `ValueError` for compatibility.
  Boolean values are not accepted as integer indices or coordinates.
- Validate annotation font sizes, colors and shape dimensions before writing;
  unsupported existing shape sizes raise `XdwUnsupportedFeatureError`.
- Add `XdwWriter.remove_annotations(page_index, *, subtype=None)` to remove all
  annotations or those matching an observed XDW subtype code on one page.
- Allow removal of annotations from documents with supported attached original
  files when saved with `compact=False`. Windows XDWAPI 9.0.11 confirmed the
  attached names, order and extracted contents. Other edits and compact writes
  remain unsupported.
- Read legacy directories that follow the primary directory and accept the
  observed original-data sequence value `0x0102`.
- Fix `insert_page` to use its normalized insertion position for oversized indices.

- Read pages, properties, annotations and page images of XDW 7/9/10 documents,
  including MRC (type 11) and lossless (type 10) pages.
- pypdf-style `XdwReader` / `XdwWriter`: copy, reorder, delete, insert, merge.
- Page rotation matching the official `XDW_RotatePage` output for the verified layouts,
  including pages with rotatable annotations and embedded-font pages.
- Add, move, re-text and delete text, sticky-note and rectangle annotations
  (colour, background, size, multi-line).
- `add_metadata` for title and user-defined properties.
- `pyxdw` command line tool.
- Decompression limits (`XdwLimits`, `XdwReader(limits=)`, `XdwLimitError`).
  LZH decode errors are now `XdwFormatError` subclasses (still `ValueError`).
- Changing the text of a text annotation turned back to 0° by quarter turns, whose
  drawing window stayed 2 px higher than its clip rectangle, edits the box of the
  clip as the official API does; other window/clip differences raise
  `XdwUnsupportedFeatureError`.
- Changing the text of a text annotation whose appearance EMF is malformed (a record
  cut short, a string outside its record, no header) raises `XdwFormatError` instead of
  `struct.error` or `UnicodeDecodeError`; a header-less EMF is no longer rewritten
  silently. A box wider or higher than 32,767 px raises `XdwUnsupportedFeatureError`,
  and a non-finite `font_size` raises `ValueError`.
- A write whose output fails pyxdw's own read-back check raises the new
  `XdwVerificationError` (an `XdwError`, and still an `AssertionError`) instead of a
  plain `AssertionError`. The 16 checks are explicit and run under `python -O` too.
- Rotating a page whose text annotation has a malformed appearance EMF raises
  `XdwFormatError` instead of `struct.error`; a box outline that is not a four-point
  polygon, or window, clip or text coordinates outside 0..32,765 px, raise
  `XdwUnsupportedFeatureError`. `XdwWriter.rotate_page` on reordered pages no longer
  replaces the writer's state when the rotation is refused.
- Changing the text of a verified one-line rotated text annotation at 90°, 180°
  or 270° now matches the official API's geometry and expanded EMF output. Font
  size changes on rotated text remain unsupported because the official API
  refuses them; unverified layouts continue to raise `XdwUnsupportedFeatureError`.
- Rotating a page whose text annotation is already rotated now accumulates the
  angle as `XDW_RotatePage` does (it wrote the step as an absolute angle); unverified
  transitions raise `XdwUnsupportedFeatureError`.
- A half turn of a sticky note or rectangle now moves only its position field to the
  front of the record, matching `XDW_RotatePage` (field order only; values unchanged).
