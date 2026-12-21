# pyxdw

Pure-Python reader and writer for DocuWorks (`.xdw`) documents.

pyxdw reads and edits XDW files without DocuWorks, XDWAPI or any Windows
component. It requires Python 3.10+ and has no runtime dependencies.
This is a personal project. Third-party origins are documented in the License
section below.

> **Unofficial.** pyxdw is not affiliated with, endorsed by or supported by
> FUJIFILM Business Innovation. DocuWorks is a registered trademark or trademark
> of FUJIFILM Business Innovation Corp. The file format was studied only by
> comparing files written by the official DocuWorks API; the published code
> contains no code or data obtained by decompiling or disassembling DocuWorks software.

Japanese: [README.ja.md](README.ja.md)

## Status

Alpha (0.6.0). Byte-level behaviour was checked against the official
DocuWorks API 9.0.11 for the cases listed in [docs/validation.md](docs/validation.md).
Tested on macOS (arm64) and Linux CI (Python 3.10–3.13); Windows compatibility
checks with DocuWorks API / Viewer are run manually.

## Install

```bash
pip install pyxdw
```

You can also install directly from GitHub (`pip install git+https://github.com/norimakicode/pyxdw.git`)
or from a local checkout (`python -m pip install .`).

## Usage

The API follows pypdf naming.

```python
from pyxdw import XdwReader, XdwWriter

reader = XdwReader("document.xdw")
print(len(reader.pages), reader.metadata.title)
for page in reader.pages:
    print(page.mediabox.width, page.mediabox.height, page.rotation)
    for image in page.images:          # JPEG / G3 / G4 / BMP, not re-encoded
        open(f"p{page.index + 1}_{image.name}", "wb").write(image.data)

with XdwWriter() as writer:
    for page in reversed(reader.pages):
        writer.add_page(page)
    writer.rotate_page(0, 90)
    writer.add_text_annotation(0, 1000, 1000, "Checked", color=(255, 0, 0))
    writer.add_metadata({"/Title": "Report"})
    writer.write("output.xdw")
```

Command line:

```bash
pyxdw info document.xdw
pyxdw info document.xdw --json
pyxdw info document.xdw --properties
pyxdw inventory /path/to/faxes > inventory.csv
pyxdw extract fax.xdw output-images --apply-rotation
```

`inventory` is the bundled CLI command for listing XDW files in a folder as
CSV. Other commands: `text`, `extract`, `extract-page`, `compact`, `select`,
`delete`, `split`, `rotate`, `merge`. `inventory --recursive` includes
subdirectories and skips symbolic links. Its CSV uses a per-run `file_id` and
omits paths and sender details by default; `--include-private` includes them.
`received_at_raw` remains the stored number, without an assumed time zone.
`info --json` omits the input path and property values; `info --properties`
includes property values, which may be sensitive. JSON distinguishes stored
pixel dimensions from displayed millimetre dimensions. `--page` and `--pages`
remain zero-based; the `--page-number` and `--page-numbers` alternatives start
at 1.

`extract` normally preserves fax G3/G4 images as stored TIFF files. With
`--apply-rotation`, it applies each fax page's display rotation to the pixels
and writes monochrome PNG files (including the corresponding swapped DPI for
quarter turns). Install the optional CLI image extra with `pip install
'pyxdw[image]'`; the library itself still has no runtime dependencies. This
option supports only G3/G4 main images, not rendered pages or annotation
composites. Preview, text and embedded-image sidecars retain their existing
extraction behavior. Output images may contain confidential document content.

Path-based XDW writes finish in a sibling temporary file before replacing the
destination. `extract` and `split` similarly publish a complete new directory;
they refuse an output directory that already exists, so use a new path for each
run. A failed write leaves an existing XDW file intact and removes staged
multi-file output. Writes to caller-provided streams are unchanged and are not
atomic. This protects filesystem publication, not DocuWorks compatibility:
Viewer/API validation is still required for any new XDW editing layout.

Expected CLI errors are one line. Exit codes are 0 for success, 1 for an
inventory with failed files, 2 for invalid arguments, 3 for I/O, 4 for invalid
XDW, 5 for unsupported layouts/features, 6 for decode limits, 7 for write
verification failures, and 8 for protected documents. Runnable scripts are
in [examples/](examples/).

## Features

| | |
|---|---|
| Read | pages, size, rotation, properties, annotations and their text, page images (including read-only WMF `1+7`/`1+JPEG*+7`/inline WMF and `JPEG*+7` pages) |
| CLI inspection | `info --json/--properties`, directory `inventory` CSV, one-based page options |
| CLI image extraction | raw TIFF/BMP by default; opt-in upright PNG for G3/G4 fax pages with Pillow |
| Output safety | atomic path replacement for single XDW files; new-directory publication for `extract`/`split` |
| Page editing | copy, reorder, delete, insert, merge documents, rotate (verified layouts; read-only WMF and `JPEG*+7` pages refuse editing/rotation) |
| Annotations | add text / sticky note / rectangle, move, change text, delete (no characters outside the BMP; rotated text supports one-line text changes at verified 90°/180°/270° layouts; changing font size on rotated text is unsupported) |
| Properties | title and user-defined properties |
| Not supported | encrypted or signed documents, binders (`.xbd`), rendering, OCR |

Operations that would produce an unverified result raise
`XdwUnsupportedFeatureError` instead of writing a file. Details:
[supported features](docs/supported_features.md), [limitations](docs/limitations.md),
[compatibility](docs/compatibility.md), [architecture](docs/architecture.md).

## Formats and public API

Reads XDW v7, v9 and v10 bodies. Page selection, merging and compaction are
verified for v7/v10; v9 writing is limited and retains earlier generations.
See [compatibility](docs/compatibility.md).

Import the main API from `pyxdw`: `XdwReader`, `XdwWriter`, `XdwPage`,
`XdwAnnotation`, `XdwError`, `XdwIndexError` and `XdwUnsupportedFeatureError`.
`XdwReader` exposes `pages`, `metadata` and `extract_text()`; page objects expose
`images`, `annotations` and `extract_text()`. `XdwWriter` provides page editing,
annotation editing, `add_metadata()` and `write()` as illustrated above.
`write()` returns `None`. The public `*_bytes` helpers remain exported from
`pyxdw`: `compact_document_bytes`, `delete_pages_bytes`, `extract_page_bytes`,
`merge_documents_bytes`, `remove_annotation_bytes`, `rotate_page_bytes`,
`select_pages_bytes`, `split_document_bytes` and `split_pages_bytes`; the full
export list is in [pyxdw/__init__.py](pyxdw/__init__.py). The corresponding
helpers `compact_document_bytes`, `extract_page_bytes`, `select_pages_bytes`,
`delete_pages_bytes`, `rotate_page_bytes` and `merge_documents_bytes` are
explicitly marked as experimental for interoperability by their CLI commands.
This caveat does not apply automatically to every `*_bytes` helper.

Writer arguments are checked before editing: values of the wrong type raise
`TypeError`, and out-of-range page or annotation indices raise `XdwIndexError`.
It inherits from both `IndexError` and `ValueError`, so handlers for either type
continue to catch out-of-range indices. It is public but is not an `XdwError`.

Use the existing writer methods as the normal entry points for annotation
creation: `add_text_annotation()`, `add_sticky_note()` and `add_rectangle()`.
`page_index` is zero-based, and `subtype` selects an observed XDW subtype code.
This example removes only sticky notes from the first page:

```python
from pyxdw import XdwReader, XdwWriter

reader = XdwReader(input_path)
writer = XdwWriter(reader)
writer.remove_annotations(0, subtype=0x1A)
writer.write(output_path, compact=False)
```

This removes sticky notes from the first page and keeps annotations on other pages;
the rectangle on the first page also remains. Use `compact=False` to save while
preserving supported original-data formats. For this attachment-bearing edit,
the default `compact=True` raises `XdwUnsupportedFeatureError`. Verification covered
annotation removal: with Windows XDWAPI 9.0.11, both attachments' names, order, and
extracted contents matched the input. If `subtype` is omitted, all annotations on the
specified page are removed, as before.
Other edits and compact writes on documents with attached original files remain
unsupported and raise `XdwUnsupportedFeatureError`.

## Known limitations

Only verified input layouts can be edited. Text annotations cannot contain
characters outside the BMP (such as emoji and some supplementary kanji). Rotated
text changes are limited to verified one-line 90°/180°/270° layouts; font-size
changes on rotated text remain unsupported.
A v9 document retains history even with `compact=True`; do not use that option
to sanitize old content. Image extraction does not render pages, and reading
stored OCR text does not perform OCR. See [limitations](docs/limitations.md)
for annotation rotation and compression differences.

The example needs an unprotected input with a verified editable layout, such
as a two-page JPEG document. It creates image files and `output.xdw` in the
current directory. Coordinates for annotations are in 0.01 mm.

## Tests

```bash
python -m unittest discover -s tests
```

XDW sample files are not distributed. Tests that need them skip unless
`PYXDW_TESTDATA` points to a folder of fixtures; see
[docs/validation.md](docs/validation.md) for how to make them with the official
DocuWorks API. The skipped modules need external fixtures, not a DocuWorks
installation. Offline tests cover codec and parser behaviour; full document
editing checks need those fixtures. See the coverage details in the validation guide.

## Acknowledgments

Special thanks to **Haruhiko Okumura**, whose public-domain ar002 compression
code contributed to the development of pyxdw's LZH codec.

In his [historical account of compression software development](https://okumuralab.org/~okumura/compression/1990.html),
Okumura welcomed redistribution and modification of his software, writing:

> 無断転載無断改変等歓迎。

We are grateful for his contributions and his spirit of open software sharing.

For details on code provenance, see [NOTICE](NOTICE) and
[Third-party origins](docs/third_party.md).

## License

[MIT License](LICENSE). Copyright (c) 2026 Norimaki Code.

Parts of the LZH codec correspond to Haruhiko Okumura's public-domain ar002 and may be
adapted from it. See [NOTICE](NOTICE) and [third-party origins](docs/third_party.md).
