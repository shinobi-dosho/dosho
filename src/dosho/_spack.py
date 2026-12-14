"""``dosho spack`` -- make the environments that run tools without containers.

``build`` installs a tool from the ``spack:`` block of its `images.yaml` entry,
and ``capture`` uses modules that a cluster already has. Both activate the
result once, in a clean shell, and save what that changed for
`dosho.environments` to read. Under the root directory, each tool has::

    <KEY>/<id>/environment.json
    <KEY>/current -> <id>

A directory is never changed once it has its `environment.json`, so that jobs
can keep running from it: an update makes another one, and moves ``current``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import click
import yaml

from dosho import environments, images
from dosho.environments import ToolEnvironment, ToolEnvironmentError

_PROFILE = "/etc/profile"
_SYSTEM_PATH = "/usr/bin:/bin"

# These scripts are fixed: all values are arguments, and never part of the text.
_ACTIVATE_VIEW = """
set -e
/usr/bin/env -0 > "$1/before"
commands=$("$2" env activate --sh "$3")
eval "$commands"
/usr/bin/env -0 > "$1/after"
"""
_LOAD_MODULES = """
dosho_out=$1 dosho_modulepath=$3
. "$2"
shift 3
if [ -n "$dosho_modulepath" ]; then export MODULEPATH="$dosho_modulepath"; fi
type module > /dev/null 2>&1 || { echo "there is no module command here" >&2; exit 1; }
module purge || exit 1
/usr/bin/env -0 > "$dosho_out/before"
for name in "$@"; do module load "$name" || exit 1; done
/usr/bin/env -0 > "$dosho_out/after"
"""

_MODULE = re.compile(r"[A-Za-z0-9_/.][A-Za-z0-9_/.+@:-]*")
_VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# What the shell, Spack and the module system keep for themselves.
_BOOKKEEPING = re.compile(
    r"_|PWD|OLDPWD|SHLVL|MODULEPATH|LOADEDMODULES|MODULESHOME|_LMFILES_"
    r"|(SPACK_|MODULES_|__MODULES_|LMOD_|__LMOD|_ModuleTable).*"
)
# They would reach every Python program that a tool starts, or replace its Python.
_PYTHON_VARIABLES = ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")


def _entry(key: str) -> dict[str, Any]:
    entries = images.manifest["images"]
    if key not in entries:
        raise click.ClickException(f"no {key!r} in images.yaml (have: {', '.join(entries)})")
    return entries[key]


def _render(key: str, site: Path | None, view: str | bool = "./view") -> str:
    """Return the `spack.yaml` for one tool."""
    spec = (_entry(key).get("spack") or {}).get("spec")
    if not spec:
        raise click.ClickException(
            f"{key} has no Spack package in images.yaml. If it is installed as a module, "
            f"use `dosho spack capture {key}`"
        )
    include = {"include": [str(site.resolve())]} if site else {}
    document = {
        "spack": {
            **include,
            "specs": [spec],
            "view": view,
            "concretizer": {"unify": True},
        }
    }
    return yaml.safe_dump(document, sort_keys=False)


def _run(argv: list[str]) -> None:
    click.echo(click.style("+ " + shlex.join(argv), fg="cyan"), err=True)
    try:
        subprocess.run(argv, check=True)
    except subprocess.CalledProcessError as exc:
        raise click.ClickException(f"`{shlex.join(argv)}` failed") from exc


def _clean_variables() -> dict[str, str]:
    """Return an environment without anything that the caller has activated."""
    kept = {name: os.environ[name] for name in ("HOME", "USER", "LOGNAME") if name in os.environ}
    return {**kept, "PATH": _SYSTEM_PATH}


def _activate(
    script: str, *args: str, extra: Mapping[str, str] | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    """Run an activation script, and return the variables before and after it."""
    with tempfile.TemporaryDirectory() as out:
        process = subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", script, "dosho", out, *args],
            env={**_clean_variables(), **(extra or {})},
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        if process.returncode != 0:
            raise click.ClickException(f"activation failed:\n{process.stderr.strip()}")
        return _read_variables(Path(out, "before")), _read_variables(Path(out, "after"))


def _read_variables(path: Path) -> dict[str, str]:
    pairs = (item.partition("=") for item in os.fsdecode(path.read_bytes()).split("\0") if item)
    return {name: value for name, _, value in pairs if _VARIABLE.fullmatch(name)}


def _changes(
    before: Mapping[str, str], after: Mapping[str, str]
) -> tuple[dict[str, str], dict[str, tuple[str, ...]], list[str]]:
    """Return what activation set, added to search paths, and removed."""
    to_set: dict[str, str] = {}
    prepend: dict[str, tuple[str, ...]] = {}
    for name, value in after.items():
        old = before.get(name, "")
        if _BOOKKEEPING.fullmatch(name) or (name in before and value == old):
            continue
        extended = bool(old) and (
            value.startswith(old + os.pathsep) or value.endswith(os.pathsep + old)
        )
        if name.endswith("PATH") or extended:
            # Entries that were there already belong to the host. Leaving them
            # out is what lets `find_command` search only the environment.
            existing = old.split(os.pathsep)
            added = [e for e in value.split(os.pathsep) if e and e not in existing]
            if added:
                prepend[name] = tuple(dict.fromkeys(added))
        else:
            to_set[name] = value
    removed = [name for name in before if name not in after and not _BOOKKEEPING.fullmatch(name)]
    return to_set, prepend, removed


def _software(specs: Iterable[Mapping[str, Any]], root: str) -> dict[str, Any]:
    """Describe one package of a `spack.lock`, or of an installed `spec.json`."""
    by_hash = {spec["hash"]: spec for spec in specs}
    compilers = {
        dependency["hash"]
        for spec in by_hash.values()
        for dependency in spec.get("dependencies", ())
        if {"c", "cxx", "fortran"} & set(dependency.get("parameters", {}).get("virtuals", ()))
    }
    externals = {digest for digest, spec in by_hash.items() if spec.get("external")}

    def names(hashes: Iterable[str]) -> list[str]:
        found = (by_hash[digest] for digest in hashes if digest in by_hash)
        return sorted({f"{spec['name']}@{spec['version']}" for spec in found})

    spec = by_hash[root]
    target = spec["arch"]["target"]
    return {
        "name": spec["name"],
        "version": spec["version"],
        "dag_hash": root,
        # A target that is not generic is a mapping, with the features of the CPU.
        "target": target["name"] if isinstance(target, dict) else target,
        "compilers": names(compilers),
        "externals": names(externals),
    }


def _installed_software(command: str) -> dict[str, Any]:
    """Describe the Spack package that a command belongs to, if it has one."""
    for prefix in Path(command).resolve().parents:
        record = prefix / ".spack" / "spec.json"
        if record.is_file():
            nodes = json.loads(record.read_text())["spec"]["nodes"]
            return _software(nodes, nodes[0]["hash"])
    return {}


def _capture_view(key: str, spack: str, directory: Path) -> ToolEnvironment:
    # Spack may be configured with variables, such as where it installs.
    active = ("SPACK_ENV", "SPACK_ENV_VIEW", "SPACK_LOADED_HASHES")
    settings = {
        name: value
        for name, value in os.environ.items()
        if name.startswith("SPACK_") and name not in active
    }
    before, after = _activate(_ACTIVATE_VIEW, spack, str(directory), extra=settings)
    to_set, prepend, removed = _changes(before, after)
    for name in _PYTHON_VARIABLES:  # a Python in a view finds its packages without them
        to_set.pop(name, None)
        prepend.pop(name, None)
    lock = json.loads((directory / "spack.lock").read_text())
    specs = [{**spec, "hash": digest} for digest, spec in lock["concrete_specs"].items()]
    return ToolEnvironment(
        directory=directory,
        key=key,
        kind="view",
        set=to_set,
        prepend=prepend,
        unset=tuple(dict.fromkeys([*_PYTHON_VARIABLES, *removed])),
        view_hash=(directory / "view" / environments.VIEW_MARKER).read_text().strip(),
        software=_software(specs, lock["roots"][0]["hash"]),
    )


def _capture_modules(key: str, modules: tuple[str, ...], base: Path) -> ToolEnvironment:
    for name in modules:
        if not _MODULE.fullmatch(name):
            raise click.ClickException(f"{name!r} is not the name of a module")
    if os.environ.get("LOADEDMODULES"):
        # They may have changed MODULEPATH, and so which modules are found.
        raise click.ClickException("modules are loaded in this shell. Run `module purge` first")
    modulepath = os.environ.get("MODULEPATH", "")
    before, after = _activate(_LOAD_MODULES, _PROFILE, modulepath, *modules)
    to_set, prepend, removed = _changes(before, after)
    environment = ToolEnvironment(
        directory=base,
        key=key,
        kind="modules",
        set=to_set,
        prepend=prepend,
        unset=tuple(dict.fromkeys([*_PYTHON_VARIABLES, *removed])),
        modules=tuple(after.get("LOADEDMODULES", "").split(os.pathsep)),
    )
    command = environment.find_command(_test_command(key)[0])
    software = _installed_software(command) if command else {}
    return dataclasses.replace(environment, software=software)


def _test_command(key: str) -> list[str]:
    command = (_entry(key).get("build") or {}).get("cmd")
    if not command:
        raise click.ClickException(f"{key} has no `cmd` in images.yaml to test it with")
    return shlex.split(command)


def _test(environment: ToolEnvironment) -> None:
    """Start the tool, with nothing from the caller's own environment."""
    name, *args = _test_command(environment.key)
    command = environment.find_command(name)
    if command is None:
        raise click.ClickException(f"{environment.key}: this environment has no {name!r}")
    with tempfile.TemporaryDirectory() as scratch:
        process = subprocess.run(
            [command, *args],
            env=environment.apply(_clean_variables()),
            cwd=scratch,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            check=False,
        )
    if process.returncode != 0:
        output = "\n".join(process.stdout.strip().splitlines()[-20:])
        raise click.ClickException(
            f"{environment.key}: `{shlex.join([name, *args])}` failed:\n{output}"
        )


def _save(environment: ToolEnvironment) -> None:
    content = environment.to_json().encode()
    environments.parse(environment.directory, content)  # never save what cannot be read
    environment.directory.mkdir(parents=True, exist_ok=True)
    path = environment.directory / environments.FILENAME
    draft = path.with_name(f".{path.name}-{secrets.token_hex(4)}")
    draft.write_bytes(content)
    draft.replace(path)


def _make_current(directory: Path) -> None:
    link = directory.parent / f".current-{secrets.token_hex(4)}"
    link.symlink_to(directory.name)
    link.replace(directory.parent / "current")


def _solve(key: str, spack: str, base: Path, site: Path | None) -> Path:
    """Choose all versions, and return the directory named after the result."""
    # If all packages are installed already, this makes the view as well. That is
    # too early: a view has its own path in its Python scripts, and it moves.
    document = _render(key, site, view=False)
    # Not `mkdtemp`, whose directories are closed to the other users of a cluster.
    draft = base / f".new-{secrets.token_hex(4)}"
    draft.mkdir(parents=True)
    try:
        (draft / "spack.yaml").write_text(document, encoding="utf-8")
        _run([spack, "-e", str(draft), "concretize"])
        digest = hashlib.sha256((draft / "spack.lock").read_bytes()).hexdigest()
        directory = base / digest[:12]
        if not directory.exists():
            draft.rename(directory)
    finally:
        shutil.rmtree(draft, ignore_errors=True)
    return directory


def _report(directory: Path) -> None:
    environment = environments.load(directory)
    software = environment.software
    described = f"{software['name']}@{software['version']}" if software else "not a Spack package"
    target = f", for {software['target']}" if software else ""
    click.echo(f"{environment.key} is now {directory} ({described}{target})")


_key = click.argument("key", metavar="KEY")
_root = click.option(
    "--root",
    required=True,
    type=click.Path(path_type=Path, file_okay=False),
    help="Directory that has the environments of all tools.",
)
_site = click.option(
    "--site",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
    help="Spack configuration of this cluster: CPU target, compiler, repositories, build caches.",
)


@click.group()
def spack() -> None:
    """Make environments that run tools without containers.

    KEY is the name of a tool in images.yaml, such as WSCLEAN.
    """


@spack.command("export")
@_key
@_site
def spack_export(key: str, site: Path | None) -> None:
    """Print the spack.yaml of a tool. This does not need Spack."""
    click.echo(_render(key, site), nl=False)


@spack.command("build")
@_key
@_root
@_site
def spack_build(key: str, root: Path, site: Path | None) -> None:
    """Install a tool with Spack, test it, and make it the current one."""
    document = _render(key, site)
    program = shutil.which("spack")
    if program is None:
        raise click.ClickException("spack is not on PATH. Source its share/spack/setup-env.sh")
    if site is None:
        click.echo(
            "No --site: this build is for the CPU and configuration of this machine", err=True
        )
    directory = _solve(key, program, root.resolve() / key, site)
    try:
        if (directory / environments.FILENAME).exists():
            environment = environments.load(directory)
            environment.check()
            _test(environment)
        else:  # new, or a build that failed before
            (directory / "spack.yaml").write_text(document, encoding="utf-8")
            _run([program, "-e", str(directory), "install", "--only-concrete"])
            environment = _capture_view(key, program, directory)
            _test(environment)
            _save(environment)
        _make_current(directory)
        _report(directory)
    except ToolEnvironmentError as exc:
        raise click.ClickException(str(exc)) from exc


@spack.command("capture")
@_key
@_root
@click.option(
    "--module",
    "modules",
    multiple=True,
    required=True,
    metavar="NAME",
    help="Module to load. Repeat it for more: they load in the order given.",
)
def spack_capture(key: str, root: Path, modules: tuple[str, ...]) -> None:
    """Record a tool that is installed as modules, and make it the current one."""
    base = root.resolve() / key
    environment = _capture_modules(key, modules, base)
    _test(environment)
    digest = hashlib.sha256(environment.to_json().encode()).hexdigest()
    environment = dataclasses.replace(environment, directory=base / digest[:12])
    try:
        if not (environment.directory / environments.FILENAME).exists():
            _save(environment)
        _make_current(environment.directory)
        _report(environment.directory)
    except ToolEnvironmentError as exc:
        raise click.ClickException(str(exc)) from exc
