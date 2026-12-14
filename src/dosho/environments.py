"""Tool environments that were activated once and recorded, for running tools
without containers.

``dosho spack build`` and ``dosho spack capture`` install or activate a tool's
environment once, and save what activation changed in ``environment.json``.
A framework reads that file and starts the tool with the same variables, so
no step needs a shell, Spack or the ``module`` command::

    environment = load(locate(root, "WSCLEAN"))
    environment.check()
    subprocess.run(
        [environment.find_command("wsclean"), ...],
        env=environment.apply(os.environ),
    )

Nothing here starts a process, and the module needs no optional dependency.
See :doc:`/concepts/environments`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
FILENAME = "environment.json"
KINDS = ("view", "modules")
#: The file in which Spack keeps a hash of what a view contains.
VIEW_MARKER = ".spack-view"

_KEY = re.compile(r"[A-Z][A-Z0-9_]*")
_VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class ToolEnvironmentError(RuntimeError):
    """An environment is missing, damaged, or not what was recorded."""


@dataclass(frozen=True)
class ToolEnvironment:
    """What activating one tool's environment changes."""

    #: The directory that has the ``environment.json``.
    directory: Path
    #: The tool's key in ``images.yaml``.
    key: str
    #: ``view`` for a Spack view, or ``modules``.
    kind: str
    #: Variables that get a value, whatever they were before.
    set: Mapping[str, str]
    #: Entries to add in front of search paths such as ``PATH``.
    prepend: Mapping[str, tuple[str, ...]]
    #: Variables to remove first.
    unset: tuple[str, ...] = ()
    #: What Spack's view marker said when this was recorded.
    view_hash: str | None = None
    #: The modules that were loaded, in order.
    modules: tuple[str, ...] = ()
    #: Name, version, Spack hash, target and compilers of the package, and the
    #: packages that came from the system. Empty if Spack did not install it.
    software: Mapping[str, Any] = field(default_factory=dict)
    #: SHA-256 of the file. It changes whenever the environment does.
    identity: str = ""

    def apply(self, base: Mapping[str, str]) -> dict[str, str]:
        """Return a copy of ``base`` with this environment activated.

        A virtual environment that is active in ``base`` is left out of the
        result, as its Python would come before that of the tool.
        """
        result = dict(base)
        if venv := result.get("VIRTUAL_ENV"):
            inherited = result.get("PATH", "").split(os.pathsep)
            own = os.path.join(venv, "bin")
            result["PATH"] = os.pathsep.join(entry for entry in inherited if entry != own)
        for name in self.unset:
            result.pop(name, None)
        result.update(self.set)
        for name, entries in self.prepend.items():
            # An empty entry would stand for the current directory.
            existing = [result[name]] if result.get(name) else []
            result[name] = os.pathsep.join([*entries, *existing])
        return result

    def find_command(self, name: str) -> str | None:
        """Return the path of a command in this environment, or None.

        Only the environment itself is searched, so a tool of the same name
        elsewhere on the host is never used by mistake.
        """
        return shutil.which(name, path=os.pathsep.join(self.prepend.get("PATH", ())))

    @property
    def python(self) -> str | None:
        """The environment's own Python, or None if it has none."""
        return self.find_command("python3")

    def check(self) -> None:
        """Check that the view is still the one that was recorded.

        Raises:
            ToolEnvironmentError: If it was removed, or rebuilt in place.
        """
        if self.kind != "view":
            return
        marker = self.directory / "view" / VIEW_MARKER
        try:
            found = marker.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ToolEnvironmentError(f"{self.key}: cannot read {marker}: {exc}") from exc
        if found != self.view_hash:
            raise ToolEnvironmentError(
                f"{self.key}: the view in {self.directory} changed after it was recorded. "
                "Build it again with `dosho spack build`"
            )

    def to_json(self) -> str:
        """Return the contents of ``environment.json``."""
        return (
            json.dumps(
                {
                    "schema_version": SCHEMA_VERSION,
                    "key": self.key,
                    "kind": self.kind,
                    "set": dict(self.set),
                    "prepend": {name: list(entries) for name, entries in self.prepend.items()},
                    "unset": list(self.unset),
                    "view_hash": self.view_hash,
                    "modules": list(self.modules),
                    "software": dict(self.software),
                },
                indent=2,
            )
            + "\n"
        )


def check_key(key: str) -> str:
    """Return ``key`` if it can be a manifest key, which also names a directory."""
    if not _KEY.fullmatch(key):
        raise ToolEnvironmentError(f"{key!r} is not a key of images.yaml, such as WSCLEAN")
    return key


def locate(root: str | Path, key: str) -> Path:
    """Return the directory of the environment that is now current for a tool.

    The result has no symbolic links. Look it up once for each run and keep it,
    so that an update during the run has no effect on it.

    Raises:
        ToolEnvironmentError: If the tool has no environment under ``root``.
    """
    current = Path(root) / check_key(key) / "current"
    try:
        return current.resolve(strict=True)
    except OSError as exc:
        raise ToolEnvironmentError(f"{key} has no environment: {current} does not exist") from exc


def load(directory: str | Path) -> ToolEnvironment:
    """Read the ``environment.json`` in a directory.

    Raises:
        ToolEnvironmentError: If it is missing or not valid.
    """
    path = Path(directory) / FILENAME
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise ToolEnvironmentError(f"cannot read {path}: {exc}") from exc
    return parse(directory, content)


def parse(directory: str | Path, content: bytes) -> ToolEnvironment:
    """Read the contents of an ``environment.json`` that belongs in a directory.

    Raises:
        ToolEnvironmentError: If they are not valid.
    """
    directory = Path(directory)
    try:
        return _parse(directory, json.loads(content), hashlib.sha256(content).hexdigest())
    except KeyError as exc:
        raise ToolEnvironmentError(f"{directory / FILENAME} has no {exc}") from exc
    except (AttributeError, TypeError, ValueError) as exc:
        raise ToolEnvironmentError(f"{directory / FILENAME} is not valid: {exc}") from exc


def _parse(directory: Path, record: Any, identity: str) -> ToolEnvironment:
    if not isinstance(record, dict):
        raise TypeError("it must be a mapping")
    if record.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"schema_version is {record.get('schema_version')!r}, and this dosho reads {SCHEMA_VERSION}"
        )
    if record["kind"] not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if not isinstance(record["software"], dict):
        raise TypeError("software must be a mapping")
    if record["kind"] == "view":
        _text(record["view_hash"], "view_hash")
    return ToolEnvironment(
        directory=directory,
        key=check_key(record["key"]),
        kind=record["kind"],
        set={_variable(name): _text(value, name) for name, value in record["set"].items()},
        prepend={
            _variable(name): tuple(_text(entry, name) for entry in _list(entries, name))
            for name, entries in record["prepend"].items()
        },
        unset=tuple(_variable(name) for name in _list(record["unset"], "unset")),
        view_hash=record["view_hash"],
        modules=tuple(_text(name, "modules") for name in _list(record["modules"], "modules")),
        software=record["software"],
        identity=identity,
    )


def _variable(name: Any) -> str:
    if not isinstance(name, str) or not _VARIABLE.fullmatch(name):
        raise ValueError(f"{name!r} is not the name of a variable")
    return name


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.isprintable():
        raise TypeError(f"{name} must be printable text")
    return value


def _list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise TypeError(f"{name} must be a list")
    return value
