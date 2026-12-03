"""Filesystem publication for already-built output; no XDW encoding here."""

from __future__ import annotations

import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def atomic_write_bytes(destination: str | os.PathLike[str], data: bytes) -> None:
    """Replace one path only after its complete bytes reach a sibling temp file.

    An existing regular file is replaced atomically. A symlink is refused so
    callers do not silently replace a link instead of its target.
    """

    path = Path(destination)
    if path.is_symlink():
        raise OSError(f"refusing to replace a symbolic link: {path}")
    staged: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=".pyxdw-", dir=path.parent, delete=False
        ) as handle:
            staged = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if path.is_symlink():
            raise OSError(f"refusing to replace a symbolic link: {path}")
        os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


@contextmanager
def staged_new_directory(destination: Path) -> Iterator[Path]:
    """Build a new output directory off to the side, then publish it at once.

    Existing targets are never merged into or removed. This prevents a failed
    multi-file extraction from exposing only the first few output files.
    """

    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"output directory already exists: {destination}")
    stage = Path(tempfile.mkdtemp(prefix=".pyxdw-", dir=destination.parent))
    try:
        yield stage
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"output directory already exists: {destination}")
        os.rename(stage, destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
