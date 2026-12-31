import os
import json
from pathlib import Path

import pytest

from reachy_companion import memory, safe_write


def test_a_whole_write_keeps_the_files_permissions_and_leaves_no_scrap(tmp_path: Path) -> None:
    """The settings file holds a key: it must stay private and never be half written."""
    path = tmp_path / ".env"
    path.write_text("OPENAI_API_KEY=old\n", encoding="utf-8")
    os.chmod(path, 0o600)

    safe_write.write_text_whole(path, "OPENAI_API_KEY=new\n")

    assert path.read_text(encoding="utf-8") == "OPENAI_API_KEY=new\n"
    assert path.stat().st_mode & 0o777 == 0o600
    assert [entry.name for entry in tmp_path.iterdir()] == [".env"]


def test_a_failed_whole_write_leaves_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever stops the write, the file a person had is still there."""
    path = tmp_path / ".env"
    path.write_text("OPENAI_API_KEY=old\n", encoding="utf-8")

    def power_cut(*_args: object) -> None:
        raise OSError("disk went away")

    monkeypatch.setattr(safe_write.os, "replace", power_cut)
    with pytest.raises(OSError):
        safe_write.write_text_whole(path, "OPENAI_API_KEY=new\n")

    assert path.read_text(encoding="utf-8") == "OPENAI_API_KEY=old\n"
    assert [entry.name for entry in tmp_path.iterdir()] == [".env"]


def test_an_unparsable_memory_store_is_set_aside_before_a_save_replaces_it(tmp_path: Path) -> None:
    """A store that reads as empty would otherwise be overwritten by the next fact."""
    path = tmp_path / "memory.v1.json"
    damaged = '{"version": 1, "facts": [{"id": "a", "text": "likes tea"'
    path.write_text(damaged, encoding="utf-8")

    assert memory._read_memory_file(path) == []
    memory._write_memory_file(path, [])

    assert (tmp_path / "memory.v1.json.bad").read_text(encoding="utf-8") == damaged
    assert json.loads(path.read_text(encoding="utf-8"))["facts"] == []
    # The first damaged copy is the one worth keeping.
    path.write_text("{again", encoding="utf-8")
    assert memory._read_memory_file(path) == []
    assert (tmp_path / "memory.v1.json.bad").read_text(encoding="utf-8") == damaged
