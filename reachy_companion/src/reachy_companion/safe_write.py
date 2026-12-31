"""Write small files so that a power cut or a bad read cannot lose them."""

import os
import shutil
import logging
import tempfile
from pathlib import Path


logger = logging.getLogger(__name__)


def write_text_whole(path: Path, text: str) -> None:
    """Replace a file's text in one step, keeping its permissions.

    Written in place, a power cut in the middle leaves an empty or half file.
    Here the old file stays until the new one is complete on disk.
    """
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        mode = 0o666 & ~_umask()
    # A name of its own: two threads saving at once must not share a scrap file.
    descriptor, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with open(descriptor, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _umask() -> int:
    current = os.umask(0)
    os.umask(current)
    return current


def drop_unreadable_copy(path: Path) -> None:
    """Erase the kept ``<name>.bad`` copy: what a person asked to forget must not stay there."""
    try:
        path.with_name(path.name + ".bad").unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not remove the kept copy of %s: %s", path.name, exc)


def keep_unreadable_copy(path: Path) -> None:
    """Set aside a store that could not be parsed, before a save replaces it.

    A store that reads as empty is overwritten by the next save. The first
    unreadable copy is kept next to it as ``<name>.bad`` for a person to mend.
    """
    kept = path.with_name(path.name + ".bad")
    if kept.exists():
        return
    try:
        shutil.copy2(path, kept)
        logger.warning("Kept the unreadable store as %s", kept.name)
    except OSError as exc:
        logger.warning("Could not keep a copy of the unreadable store %s: %s", path.name, exc)
