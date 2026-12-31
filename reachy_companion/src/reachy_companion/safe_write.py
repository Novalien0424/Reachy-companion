"""Write small files so that a power cut or a bad read cannot lose them."""

import os
import shutil
import logging
from pathlib import Path


logger = logging.getLogger(__name__)


def write_text_whole(path: Path, text: str) -> None:
    """Replace a file's text in one step, keeping its permissions.

    Written in place, a power cut in the middle leaves an empty or half file.
    Here the old file stays until the new one is complete on disk.
    """
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        mode = None
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            if mode is not None:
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
