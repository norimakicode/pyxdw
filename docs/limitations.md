# Limitations

- No rendering: pyxdw cannot draw a page; it returns the stored image data.
- Rotation is refused for page layouts and annotation types that were not verified.
  In XDWAPI 9.0.11, a fresh process may refuse its first target rotation with
  `0x80040004`; one successful `XDW_GetAnnotationInformation` call on a separate
  read-only document is sufficient for the tested target, while
  `XDW_GetDocumentInformation`, `XDW_GetPageInformation`, and open/close alone
  are not. This is an observed process-state condition of the official API.
- Nested sticky notes, markers and multi-line text annotations are not rotated.
- Rotating again a page whose text annotation is already rotated reproduces the
  official result for every step from 90°, 180° and 270°. A text box back at 0°
  after a quarter-turn round trip (its window 2 px higher than its clip) can
  only be turned by +90; other steps from there, and text boxes whose drawing
  does not match the verified layout, raise `XdwUnsupportedFeatureError`. pyxdw
  writes the document after every rotation, so two rotations in one writer give
  the result of the official API saving between them, which differs slightly
  (window, position, field order) from two turns on one official handle.
- Text changes on verified one-line rotated text annotations at 90°, 180° and
  270° are supported and were compared with XDWAPI 9.0.11 output. Font-size
  changes remain unsupported because the official API refuses them. Other
  rotated layouts, non-zero `%TextRotationAngle`, and font escapement/orientation
  combinations that do not match the verified drawing structure raise
  `XdwUnsupportedFeatureError`. A text box turned back to 0° whose window
  is 2 px higher than its clip rectangle (after quarter turns) is edited as the box
  of its clip, as the official API does (values compared; field order and the 1 px
  bounds of a one-character box differ as for any text edit; DocuWorks Viewer
  shows it identically). Any other difference between window and clip, or a drawing
  that does not match the verified layout, raises `XdwUnsupportedFeatureError`.
- A text annotation's box can be at most 32,767 px (about 2.77 m at 300 dpi) wide or
  high after a text change; longer text raises `XdwUnsupportedFeatureError`. The
  official API's own limit has not been compared.
- The LZH encoder is not bit-identical to DocuWorks: about one byte in rare cases
  differs while decoding to the same data.
- The official writer leaves uninitialised padding in rotated text records; pyxdw
  writes zeros there, so those bytes differ.
- WMF pages (`1+7`, `1+JPEG*+7`, inline WMF `tag 0x87`, including documents
  mixing EMF type 4 and WMF type 1) and multi-JPEG pages without a vector layer
  (`JPEG*+7`) are supported for reading only (`info`, `inventory`, preview BMP,
  embedded JPEG extraction). WMF rendering/text extraction is not implemented,
  and any write, compact, or rotation operation on a document containing these
  layouts raises `XdwUnsupportedFeatureError`.
- Encrypted, signed and binder documents are not supported.
- For documents with attached original files, only annotation removal on a page is
  supported, and it must be saved with `compact=False`. This path was checked with
  Windows XDWAPI 9.0.11 for attachment names, order and extracted contents. Other
  edits and compact writes raise `XdwUnsupportedFeatureError`. On the tested
  attachment-bearing input, no-op saves and annotation removal
  with `compact=False` preserved both original files in XDWAPI and Viewer 9.0.11
  checks. Default/compact writes were refused before creating an output file.
- Automated Linux CI (Python 3.10–3.13) runs the offline test suite in normal
  and `-O` modes; Windows XDWAPI and Viewer checks remain manual.
- Decoding is bounded by `XdwLimits` (pass `XdwReader(path, limits=XdwLimits(...))`).
  Defaults: 64 MiB per LZH stream, 16 MiB for metadata and for an annotation
  appearance, 512 MiB and 65,535 pixels per side for an image, and 1 GiB of LZH
  output in total per reader. A document beyond these raises `XdwLimitError`.
  The total counts decoded LZH bytes only; it is not a limit on process memory
  (copies, BMP/TIFF assembly and Python overhead are not counted, and one decode
  briefly needs about twice its output).
