"""Command-line interface for the verified XDW reader and writer subset."""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from .errors import (
    XdwError,
    XdwFormatError,
    XdwLimitError,
    XdwProtectedDocumentError,
    XdwUnsupportedFeatureError,
    XdwUnsupportedLayoutError,
    XdwVerificationError,
)
from .output import atomic_write_bytes, staged_new_directory
from .reader import XdwReader
from .writer import (
    compact_document_bytes,
    delete_pages_bytes,
    extract_page_bytes,
    merge_documents_bytes,
    rotate_page_bytes,
    select_pages_bytes,
    split_pages_bytes,
)

COMMANDS = {
    "info",
    "inventory",
    "text",
    "extract",
    "extract-page",
    "compact",
    "select",
    "delete",
    "split",
    "rotate",
    "merge",
}

_INVENTORY_COLUMNS = (
    "file_id", "path", "status", "error", "format_version", "pages",
    "generations", "processing_flag", "received_at_raw", "station_name",
    "station_id", "caller_number", "dial_in", "address_book_name",
)


def _page_indices(value: str) -> tuple[int, ...]:
    try:
        indices = tuple(int(item.strip()) for item in value.split(",") if item.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "pages must be comma-separated integers"
        ) from exc
    if not indices:
        raise argparse.ArgumentTypeError("at least one page index is required")
    return indices


def _one_based_page_indices(value: str) -> tuple[int, ...]:
    indices = _page_indices(value)
    if any(index < 1 for index in indices):
        raise argparse.ArgumentTypeError("page numbers must start at 1")
    return tuple(index - 1 for index in indices)


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def _add_single_page_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--page", type=int, help="zero-based page index (existing syntax)")
    group.add_argument("--page-number", type=_positive_int, help="one-based page number")


def _requested_page(args: argparse.Namespace) -> int:
    return args.page if args.page is not None else args.page_number - 1


def _add_page_list_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--pages", type=_page_indices, help="zero-based page indices")
    group.add_argument(
        "--page-numbers", type=_one_based_page_indices,
        help="one-based page numbers, separated by commas",
    )


def _requested_pages(args: argparse.Namespace) -> tuple[int, ...]:
    return args.pages if args.pages is not None else args.page_numbers


def _add_history_options(parser: argparse.ArgumentParser) -> None:
    """Add safe compact output with an explicit append-history opt-out."""

    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--compact",
        dest="compact",
        action="store_true",
        default=True,
        help="write only current pages (default)",
    )
    group.add_argument(
        "--preserve-history",
        dest="compact",
        action="store_false",
        help="retain DocuWorks-style append-only history",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyxdw",
        description="Read and experimentally edit observed DocuWorks XDW layouts",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    info = commands.add_parser(
        "info", help="show current and historical page structure"
    )
    info.add_argument("path", type=Path)
    info.add_argument(
        "--properties", action="store_true",
        help="include document property values, which may contain personal information",
    )
    info.add_argument("--json", action="store_true", help="write structured JSON")

    inventory = commands.add_parser(
        "inventory", help="list XDW files in a directory as CSV"
    )
    inventory.add_argument("directory", type=Path)
    inventory.add_argument("--recursive", action="store_true", help="include subdirectories")
    inventory.add_argument(
        "--include-private", action="store_true",
        help="include paths and sender information, which may identify people",
    )

    text = commands.add_parser("text", help="extract EMF or stored OCR text")
    text.add_argument("path", type=Path)
    text.add_argument(
        "--annotations", action="store_true", help="include annotation EMF text"
    )
    text.add_argument(
        "--layout", action="store_true", help="sort by coordinates and expose cell gaps"
    )

    extract = commands.add_parser(
        "extract", help="extract known page images, previews and text"
    )
    extract.add_argument("source", type=Path)
    extract.add_argument("output_dir", type=Path)
    extract.add_argument(
        "--layout", action="store_true", help="write coordinate-layout text"
    )
    extract.add_argument(
        "--apply-rotation", action="store_true",
        help="export G3/G4 main images as upright PNG (requires optional Pillow)",
    )

    extract_page = commands.add_parser(
        "extract-page", help="write one compact zero-based page as XDW"
    )
    extract_page.add_argument("source", type=Path)
    extract_page.add_argument("output", type=Path)
    _add_single_page_options(extract_page)

    compact = commands.add_parser(
        "compact", help="remove old generations and unreferenced resources"
    )
    compact.add_argument("source", type=Path)
    compact.add_argument("output", type=Path)

    select = commands.add_parser(
        "select", help="write selected/reordered zero-based pages"
    )
    select.add_argument("source", type=Path)
    select.add_argument("output", type=Path)
    _add_page_list_options(select)
    _add_history_options(select)

    delete = commands.add_parser("delete", help="delete zero-based pages")
    delete.add_argument("source", type=Path)
    delete.add_argument("output", type=Path)
    _add_page_list_options(delete)
    _add_history_options(delete)

    split = commands.add_parser("split", help="write one XDW per current page")
    split.add_argument("source", type=Path)
    split.add_argument("output_dir", type=Path)
    split.add_argument(
        "--pages-per-file",
        type=_positive_int,
        default=1,
        metavar="N",
        help="write consecutive chunks of N pages (default: 1)",
    )

    rotate = commands.add_parser(
        "rotate", help="rotate one zero-based observed page clockwise by an increment"
    )
    rotate.add_argument("source", type=Path)
    rotate.add_argument("output", type=Path)
    _add_single_page_options(rotate)
    rotate.add_argument("--degrees", required=True, type=int, choices=(90, 180, 270))
    _add_history_options(rotate)

    merge = commands.add_parser(
        "merge", help="merge observed v7/v10 XDW documents (mixed output is v10)"
    )
    merge.add_argument("output", type=Path)
    merge.add_argument("sources", type=Path, nargs="+")
    return parser


def _page_info(page) -> dict:
    thumbnail = page.thumbnail
    display_box = (
        page.mediabox
        if page.width_mm is not None and page.height_mm is not None
        else None
    )
    return {
        "index": page.index,
        "resource_types": page.resource_types,
        "width_mm": page.width_mm,
        "height_mm": page.height_mm,
        "display_width_mm": (
            display_box.width * 25.4 / 72 if display_box is not None else None
        ),
        "display_height_mm": (
            display_box.height * 25.4 / 72 if display_box is not None else None
        ),
        "pixel_width": page.pixel_width,
        "pixel_height": page.pixel_height,
        "dpi": page.dpi,
        "rotation": page.rotation,
        "embedded_images": sum(image.format == "JPEG" for image in page.images),
        "annotations": len(page.annotations),
        "ocr_resources": len(page.ocr_resources),
        "thumbnail": (
            {"width": thumbnail.width, "height": thumbnail.height}
            if thumbnail is not None else None
        ),
    }


def _info_json(reader: XdwReader, properties: bool) -> dict:
    result = {
        "format_version": reader.format_version,
        "page_count": reader.page_count,
        "generation_count": len(reader.generations),
        "generations": [
            {
                "index": generation.index,
                "page_count": len(generation.pages),
                "directory_offset": generation.directory.offset,
                "removed_resource_offsets": generation.removed_resource_offsets,
                "pages": [_page_info(page) for page in generation.pages],
            }
            for generation in reader.generations
        ],
    }
    if properties:
        result["properties"] = {
            "raw": dict(reader.metadata),
            "typed": dict(reader.typed_metadata),
        }
    return result


def _print_info(path: Path, *, properties: bool = False, as_json: bool = False) -> None:
    reader = XdwReader(path)
    if as_json:
        print(json.dumps(_info_json(reader, properties), ensure_ascii=False, indent=2))
        return
    print(
        f"{path}: XDW format v{reader.format_version}, "
        f"{reader.page_count} pages, {len(reader.generations)} generations"
    )
    for generation in reader.generations:
        print(
            f"generation {generation.index}: {len(generation.pages)} pages, "
            f"directory=0x{generation.directory.offset:X}, "
            f"removed={list(map(hex, generation.removed_resource_offsets))}"
        )
        for page in generation.pages:
            summary = _page_info(page)
            dimensions = (
                f"{page.width_mm:.2f}x{page.height_mm:.2f} mm"
                if page.width_mm is not None and page.height_mm is not None
                else "dimensions unknown"
            )
            display = (
                f", display={summary['display_width_mm']:.2f}x"
                f"{summary['display_height_mm']:.2f} mm"
                if summary["display_width_mm"] is not None
                else ""
            )
            pixels = (
                f", stored={page.pixel_width}x{page.pixel_height} px"
                if page.pixel_width is not None and page.pixel_height is not None
                else ""
            )
            print(
                f"  page {page.index}: types={page.resource_types}, "
                f"{dimensions}{display}{pixels}, rotation={page.rotation}, "
                f"embedded_images={summary['embedded_images']}, "
                f"annotations={summary['annotations']}, ocr_resources={summary['ocr_resources']}, "
                "thumbnail="
                + (
                    f"{summary['thumbnail']['width']}x{summary['thumbnail']['height']}"
                    if summary["thumbnail"] is not None
                    else "none"
                )
            )
    if properties:
        for name, value in reader.typed_metadata.items():
            print(f"property {name}={value!r}")


def _error_kind(exc: Exception) -> tuple[str, int]:
    if isinstance(exc, XdwLimitError):
        return "limit", 6
    if isinstance(exc, XdwVerificationError):
        return "verification", 7
    if isinstance(exc, XdwProtectedDocumentError):
        return "protected", 8
    if isinstance(exc, (XdwUnsupportedFeatureError, XdwUnsupportedLayoutError)):
        return "unsupported", 5
    if isinstance(exc, XdwFormatError):
        return "format", 4
    if isinstance(exc, OSError):
        return "io", 3
    if isinstance(exc, (ValueError, IndexError)):
        return "argument", 2
    return "xdw", 4


def _error_message(exc: Exception) -> str:
    return " ".join(str(exc).split()) or type(exc).__name__


def _inventory(directory: Path, *, recursive: bool, include_private: bool) -> int:
    if not directory.is_dir():
        raise NotADirectoryError(f"not a directory: {directory}")
    entries = directory.rglob("*") if recursive else directory.iterdir()
    paths = sorted(
        (path for path in entries if path.suffix.lower() == ".xdw"
         and path.is_file() and not path.is_symlink()),
        key=lambda path: str(path).casefold(),
    )
    writer = csv.DictWriter(sys.stdout, fieldnames=_INVENTORY_COLUMNS)
    writer.writeheader()
    failures = 0
    for index, path in enumerate(paths, 1):
        row = dict.fromkeys(_INVENTORY_COLUMNS, "")
        row["file_id"] = index
        if include_private:
            row["path"] = str(path)
        try:
            reader = XdwReader(path)
            properties = reader.typed_metadata
            row.update(
                status="ok",
                format_version=reader.format_version,
                pages=reader.page_count,
                generations=len(reader.generations),
                processing_flag=properties.get("usrdef_処理フラグ", ""),
                received_at_raw=properties.get("usrdef_受信日時", ""),
            )
            if include_private:
                row.update(
                    station_name=properties.get("usrdef_相手局名", ""),
                    station_id=properties.get("usrdef_相手局ID", ""),
                    caller_number=properties.get("usrdef_発信者番号", ""),
                    dial_in=properties.get("usrdef_ダイヤルイン情報", ""),
                    address_book_name=properties.get("usrdef_宛先帳登録名", ""),
                )
        except (XdwError, OSError) as exc:
            kind, _ = _error_kind(exc)
            row["status"] = kind
            row["error"] = _error_message(exc) if include_private else kind
            failures += 1
        writer.writerow(row)
    return 1 if failures else 0


def _extract_into(
    reader: XdwReader,
    output: Path,
    extraction_mode: str = "plain",
    *,
    apply_rotation: bool = False,
) -> int:
    image_module = None
    if apply_rotation:
        # Preflight every page before creating an output directory. This option
        # deliberately does not pretend that a mixed or rendered page is a fax.
        for index, page in enumerate(reader.pages, 1):
            if page.resource_types[0] not in {8, 9} or page.main_image_tiff is None:
                raise XdwUnsupportedFeatureError(
                    f"page {index} is not a supported G3/G4 fax image"
                )
            if page.rotation not in {0, 90, 180, 270}:
                raise XdwUnsupportedFeatureError(
                    f"page {index} has an unsupported rotation: {page.rotation}"
                )
        try:
            from PIL import Image as image_module
        except ImportError as exc:
            raise XdwUnsupportedFeatureError(
                "--apply-rotation requires Pillow; install pyxdw[image]"
            ) from exc
    output.mkdir(parents=True, exist_ok=True)
    written = 0
    for index, page in enumerate(reader.pages, 1):
        stem = f"page_{index:03d}"
        if page.main_image_bmp is not None:
            (output / f"{stem}.bmp").write_bytes(page.main_image_bmp)
            written += 1
        if page.main_image_tiff is not None:
            if apply_rotation:
                if image_module is None:
                    raise XdwUnsupportedFeatureError("Pillow is required for image rotation")
                with image_module.open(io.BytesIO(page.main_image_tiff)) as image:
                    image.load()
                    if image.mode != "1":
                        raise XdwUnsupportedFeatureError(
                            f"page {index} is not a monochrome fax image"
                        )
                    turns = {
                        0: None,
                        90: image_module.Transpose.ROTATE_270,
                        180: image_module.Transpose.ROTATE_180,
                        270: image_module.Transpose.ROTATE_90,
                    }
                    oriented = image.transpose(turns[page.rotation]) if page.rotation else image
                    xdpi, ydpi = page.dpi
                    if page.rotation in {90, 270}:
                        xdpi, ydpi = ydpi, xdpi
                    oriented.save(output / f"{stem}.png", format="PNG", dpi=(xdpi, ydpi))
            else:
                (output / f"{stem}.tif").write_bytes(page.main_image_tiff)
            written += 1
        if page.application_data is not None:
            (output / f"{stem}.emf").write_bytes(page.application_data)
            written += 1
        if page.preview_bmp is not None:
            (output / f"{stem}_preview.bmp").write_bytes(page.preview_bmp)
            written += 1
        text = page.extract_text(extraction_mode=extraction_mode)
        if text:
            (output / f"{stem}.txt").write_text(text, encoding="utf-8")
            written += 1
        # page.images also lists the page's own TIFF/BMP (pypdf style); those were written above.
        embedded = [image for image in page.images if image.format == "JPEG"]
        if embedded:
            folder = output / f"{stem}_images"
            folder.mkdir(parents=True, exist_ok=True)
            for image in embedded:
                (folder / f"image_{image.index + 1:03d}{image.extension}").write_bytes(image.data)
            written += len(embedded)
    return written


def _extract(
    reader: XdwReader,
    output: Path,
    extraction_mode: str = "plain",
    *,
    apply_rotation: bool = False,
) -> int:
    with staged_new_directory(output) as staged:
        return _extract_into(
            reader, staged, extraction_mode, apply_rotation=apply_rotation
        )


def _run_command(args: argparse.Namespace) -> int:
    if args.command == "info":
        _print_info(args.path, properties=args.properties, as_json=args.json)
    elif args.command == "inventory":
        return _inventory(
            args.directory, recursive=args.recursive,
            include_private=args.include_private,
        )
    elif args.command == "text":
        content = XdwReader(args.path).extract_text(
            extraction_mode="layout" if args.layout else "plain",
            include_annotations=args.annotations,
        )
        print(content, end="" if content.endswith("\n") else "\n")
    elif args.command == "extract":
        count = _extract(
            XdwReader(args.source),
            args.output_dir,
            extraction_mode="layout" if args.layout else "plain",
            apply_rotation=args.apply_rotation,
        )
        print(f"wrote {count} files to {args.output_dir}")
    elif args.command == "extract-page":
        atomic_write_bytes(args.output, extract_page_bytes(XdwReader(args.source), _requested_page(args)))
        print(f"wrote compact page to {args.output}; interoperability is experimental")
    elif args.command == "compact":
        atomic_write_bytes(args.output, compact_document_bytes(args.source))
        print(
            f"wrote compact document to {args.output}; interoperability is experimental"
        )
    elif args.command == "select":
        data = select_pages_bytes(XdwReader(args.source), _requested_pages(args))
        if args.compact:
            data = compact_document_bytes(data)
        atomic_write_bytes(args.output, data)
        print(f"wrote {args.output}; DocuWorks interoperability is experimental")
    elif args.command == "delete":
        data = delete_pages_bytes(XdwReader(args.source), _requested_pages(args))
        if args.compact:
            data = compact_document_bytes(data)
        atomic_write_bytes(args.output, data)
        print(f"wrote {args.output}; DocuWorks interoperability is experimental")
    elif args.command == "split":
        parts = split_pages_bytes(XdwReader(args.source), args.pages_per_file)
        with staged_new_directory(args.output_dir) as staged:
            for index, data in enumerate(parts, 1):
                if args.pages_per_file == 1:
                    name = f"page_{index:03d}.xdw"
                else:
                    name = f"part_{index:03d}.xdw"
                (staged / name).write_bytes(data)
        print(f"wrote {len(parts)} XDW files to {args.output_dir}")
    elif args.command == "rotate":
        data = rotate_page_bytes(XdwReader(args.source), _requested_page(args), args.degrees)
        if args.compact:
            data = compact_document_bytes(data)
        atomic_write_bytes(args.output, data)
        print(f"wrote {args.output}; DocuWorks interoperability is experimental")
    elif args.command == "merge":
        if len(args.sources) < 2:
            raise ValueError("merge requires at least two source files")
        data = merge_documents_bytes(XdwReader(path) for path in args.sources)
        atomic_write_bytes(args.output, data)
        print(f"wrote {args.output}; DocuWorks interoperability is experimental")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    # Keep ``pyxdw document.xdw`` as shorthand for ``pyxdw info document.xdw``.
    if arguments and arguments[0] not in COMMANDS and not arguments[0].startswith("-"):
        arguments.insert(0, "info")
    args = _parser().parse_args(arguments)
    try:
        return _run_command(args)
    except (XdwError, OSError, ValueError, IndexError) as exc:
        kind, code = _error_kind(exc)
        print(f"pyxdw: {kind}: {_error_message(exc)}", file=sys.stderr)
        return code


if __name__ == "__main__":
    sys.exit(main())
