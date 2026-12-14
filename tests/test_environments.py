"""Tests for `dosho.environments`, which runs tools from recorded environments."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from dosho import environments
from dosho.environments import ToolEnvironment, ToolEnvironmentError


def _tool(path: Path, text: str = "#!/bin/sh\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def _view(directory: Path, **changes) -> ToolEnvironment:
    """Write an environment with a view that has one tool, and return it."""
    _tool(directory / "view/bin/wsclean")
    (directory / "view/.spack-view").write_text("abc\n")
    values = {
        "directory": directory,
        "key": "WSCLEAN",
        "kind": "view",
        "set": {"OPENBLAS_NUM_THREADS": "1"},
        "prepend": {"PATH": (str(directory / "view/bin"),)},
        "unset": ("PYTHONPATH",),
        "view_hash": "abc",
        "software": {"name": "wsclean", "version": "3.6"},
        **changes,
    }
    environment = ToolEnvironment(**values)
    (directory / environments.FILENAME).write_text(environment.to_json())
    return environments.load(directory)


def test_apply_activates_a_copy(tmp_path):
    environment = _view(tmp_path)
    base = {"PATH": "/usr/bin", "PYTHONPATH": "/host", "OPENBLAS_NUM_THREADS": "8", "KEPT": "1"}
    before = dict(base)

    assert environment.apply(base) == {
        "PATH": f"{tmp_path}/view/bin:/usr/bin",
        "OPENBLAS_NUM_THREADS": "1",
        "KEPT": "1",
    }
    assert base == before


def test_apply_adds_no_empty_entry_to_a_search_path(tmp_path):
    """An empty entry of PATH means the current directory."""
    environment = _view(tmp_path)
    assert environment.apply({})["PATH"] == f"{tmp_path}/view/bin"
    assert environment.apply({"PATH": ""})["PATH"] == f"{tmp_path}/view/bin"


def test_apply_leaves_out_the_active_virtual_environment(tmp_path):
    environment = _view(tmp_path, unset=("VIRTUAL_ENV",))
    result = environment.apply({"VIRTUAL_ENV": "/venv", "PATH": "/venv/bin:/usr/bin"})
    assert result == {"PATH": f"{tmp_path}/view/bin:/usr/bin", "OPENBLAS_NUM_THREADS": "1"}


def test_find_command_never_looks_on_the_host(tmp_path, monkeypatch):
    environment = _view(tmp_path / "environment")
    host = _tool(tmp_path / "host/only-here").parent
    monkeypatch.setenv("PATH", f"{host}:{os.environ['PATH']}")

    assert environment.find_command("wsclean") == f"{tmp_path}/environment/view/bin/wsclean"
    assert environment.find_command("only-here") is None
    assert environment.python is None
    _tool(tmp_path / "environment/view/bin/python3")
    assert environment.python == f"{tmp_path}/environment/view/bin/python3"


def test_find_command_without_a_search_path_finds_nothing(tmp_path):
    assert _view(tmp_path, prepend={}).find_command("sh") is None


def test_check_notices_a_view_that_changed(tmp_path):
    environment = _view(tmp_path)
    environment.check()

    (tmp_path / "view/.spack-view").write_text("other")
    with pytest.raises(ToolEnvironmentError, match="changed after it was recorded"):
        environment.check()
    (tmp_path / "view/.spack-view").unlink()
    with pytest.raises(ToolEnvironmentError, match="cannot read"):
        environment.check()


def test_the_identity_changes_with_the_record(tmp_path):
    first = _view(tmp_path / "a", prepend={})
    same = _view(tmp_path / "b", prepend={})
    other = _view(tmp_path / "c", prepend={}, view_hash="def")
    assert first.identity == same.identity != other.identity


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"schema_version": 2}, "schema_version is 2"),
        ({"kind": "conda"}, "kind must be one of"),
        ({"key": "../WSCLEAN"}, "is not a key"),
        ({"set": {"A-B": "1"}}, "not the name of a variable"),
        ({"set": ["A"]}, "is not valid"),
        ({"set": {"A": 1}}, "must be printable text"),
        ({"set": {"A": "1\n2"}}, "must be printable text"),
        ({"prepend": {"PATH": "/bin"}}, "must be a list"),
        ({"view_hash": None}, "view_hash must be"),
        ({"software": None}, "software must be a mapping"),
    ],
)
def test_load_refuses_a_record_that_is_not_valid(tmp_path, change, message):
    _view(tmp_path)
    path = tmp_path / environments.FILENAME
    path.write_text(json.dumps({**json.loads(path.read_text()), **change}))
    with pytest.raises(ToolEnvironmentError, match=message):
        environments.load(tmp_path)


@pytest.mark.parametrize("content", [None, "{", "[]", "{}"])
def test_load_refuses_a_damaged_file(tmp_path, content):
    if content is not None:
        (tmp_path / environments.FILENAME).write_text(content)
    with pytest.raises(ToolEnvironmentError, match=r"environment\.json"):
        environments.load(tmp_path)


def test_locate_gives_a_directory_that_an_update_does_not_move(tmp_path):
    for name in ("old", "new"):
        (tmp_path / "WSCLEAN" / name).mkdir(parents=True)
    current = tmp_path / "WSCLEAN/current"
    current.symlink_to("old")
    found = environments.locate(tmp_path, "WSCLEAN")
    current.unlink()
    current.symlink_to("new")

    assert found == (tmp_path / "WSCLEAN/old").resolve()
    assert environments.locate(tmp_path, "WSCLEAN").name == "new"


@pytest.mark.parametrize(
    ("key", "message"), [("QUARTICAL", "has no environment"), ("../etc", "is not a key")]
)
def test_locate_refuses(tmp_path, key, message):
    with pytest.raises(ToolEnvironmentError, match=message):
        environments.locate(tmp_path, key)
