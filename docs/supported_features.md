# Supported features

Levels:
- **verified (write)** = output compared with the official DocuWorks API 9.0.11 and
  opened in DocuWorks Viewer;
- **verified (read)** = values compared with what the official API reports for the
  test files; reading a further 746 real-world files without error is a robustness
  check, not proof that every value was correct;
- **implemented** = works on the test files but not compared against the official API;
- **unsupported** = raises an error.

| Feature | Level |
|---|---|
| Read page count, size, rotation, page layout | verified (read) |
| Read WMF (`1+7`, `1+JPEG*+7`, inline WMF, including mixed EMF+WMF documents) and `JPEG*+7` pages (metadata, preview BMP, embedded JPEGs) | implemented (read-only; edits and rotation raise `XdwUnsupportedFeatureError`) |
| Read properties (title, user-defined) | verified (read) |
| Read annotations: type, position, size, text | verified (read) |
| CLI `info --json/--properties`, directory `inventory` CSV, one-based page options and categorized errors | implemented |
| Extract page images (JPEG, G3/G4 as TIFF, BMP), preview BMP | implemented |
| CLI `extract --apply-rotation`: G3/G4 main image as upright monochrome PNG, display DPI carried over; optional Pillow | implemented (synthetic pixel tests; not a page render or annotation composite) |
| Atomic filesystem publication: path-based XDW writes; new-directory `extract`/`split` | implemented (failure-injection tests; does not establish DocuWorks interoperability; caller streams are not atomic) |
| Extract text of text annotations / OCR text | implemented |
| Copy, reorder, delete, insert pages; merge documents (v7/v10 bodies) | verified |
| Rotate pages: verified layouts in `SUPPORTED_PAGE_LAYOUTS`, embedded-font pages, inline EMF | verified (byte match except explained padding); read-only WMF (`1+7`/`1+JPEG*+7`/inline WMF) and `JPEG*+7` layouts raise `XdwUnsupportedFeatureError` |
| Rotate pages carrying text / sticky-note / rectangle annotations | verified |
| Rotate again a page whose text annotation is already rotated | verified (all steps from 90°/180°/270°; from 0° after a quarter-turn round trip only +90); others raise `XdwUnsupportedFeatureError` |
| Rotate pages with other annotations, stamps, seals, annotated OCR scans | unsupported (the official API refuses too) |
| Add text annotation (font size, colour, background, multi-line) | verified |
| Annotation text outside the BMP (𠮷, emoji) | unsupported |
| Re-text a verified one-line text annotation rotated to 90°, 180° or 270° (shorter, same-length or longer text) | verified (write; compared with XDWAPI 9.0.11) |
| Change font size on a rotated text annotation, or re-text other rotated layouts | unsupported (`XdwUnsupportedFeatureError`; the official API rejects font-size changes in tested cases) |
| Re-text a text annotation turned back to 0° whose window is 2 px higher than its clip | verified (values match the official API; Viewer 2026-10-20); other window/clip differences raise `XdwUnsupportedFeatureError` |
| Add sticky note / rectangle (colour, fill, border, size) | verified |
| Rectangle with a transparent fill | verified (Viewer re-checked 2026-10-19 after the template rewrite) |
| Move, re-text, delete annotations | verified |
| Remove annotations selected by observed XDW subtype code on one page | verified (Windows XDWAPI 9.0.11; see result below) |
| Remove annotations from documents with supported attached original files (`compact=False`) | verified (Windows XDWAPI 9.0.11; attached names, order and extracted contents matched) |
| Other edits or compact writes on documents with attached original files | unsupported (`XdwUnsupportedFeatureError`) |
| `add_metadata` (title, user-defined properties) | verified |
| Encrypted / password-protected / signed documents | unsupported (`XdwProtectedDocumentError`) |
| Binders `.xbd`, rendering pages, OCR | unsupported |

Visual confirmation of rotated text edits was performed with Mac DW Viewer Light;
Windows Viewer has not been checked. The XDWAPI 9.0.11 file comparison covers
the nine text and geometry cases listed above.

## Page-scoped annotation deletion compatibility check

On Windows with XDWAPI 9.0.11, removing the two sticky notes from page 1 left
the rectangle at `(5000, 3500)` on page 1 and the sticky note at `(1800, 1400)`
on page 2. The annotation types, counts and positions matched the official API's
deletion result. Viewer visual review passed, and XDWAPI reported the same state
after saving through Viewer. This check covers annotation types, counts and
positions for this input document; whole-file binary equality is outside the
pass criteria. The result was verified with XDWAPI 9.0.11 and DocuWorks Viewer on Windows.
