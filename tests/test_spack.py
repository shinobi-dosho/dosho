"""Tests for the `dosho spack` commands, with a fake Spack and fake modules."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from dosho import _spack, cli, environments, images

_FAKE_SPACK = r"""#!/bin/bash
set -e
here=$(dirname "$0")
echo "$*" >> "$here/calls"
if [ "$1 $2" = "env activate" ]; then
    printf 'export SPACK_ENV=%q;\n' "$4"
    printf 'export PATH=%q;\n' "$4/view/bin:$PATH"
    printf 'export PYTHONPATH=%q;\n' "$4/view/lib/python"
    printf 'export OPENBLAS_NUM_THREADS=1;\n'
    exit
fi
case "$3" in
    concretize)
        grep -q 'view: false' "$2/spack.yaml"
        cp "$here/lock.json" "$2/spack.lock" ;;
    install)
        test ! -e "$here/broken-install"
        grep -q 'view: ./view' "$2/spack.yaml"
        mkdir -p "$2/view/bin"
        cp "$here/wsclean" "$2/view/bin/wsclean"
        cksum < "$2/spack.lock" > "$2/view/.spack-view" ;;
esac
"""

_FAKE_PROFILE = r"""
module() {
    case "$1 $2" in
        purge*) ;;
        "load meta/1") export LOADEDMODULES=$2 MODULEPATH="/extra:$MODULEPATH" ;;
        "load wsclean")
            case "$MODULEPATH" in /extra:/site) ;; *) echo "no wsclean" >&2; return 1 ;; esac
            export LOADEDMODULES="$LOADEDMODULES:wsclean/3.6" PATH="@PREFIX@/bin:$PATH"
            export PYTHONPATH=/modules/python OPENBLAS_NUM_THREADS=1 ;;
        *) echo "no module $2" >&2; return 1 ;;
    esac
}
"""

_WORKING = '#!/bin/sh\ntest "$OPENBLAS_NUM_THREADS" = 1 && test -z "$FROM_CALLER"\n'


def _executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def _lock(version: str) -> str:
    arch = {"platform": "linux", "platform_os": "rhel9", "target": "x86_64_v3"}
    compiler = {"hash": "g", "parameters": {"deptypes": ["build"], "virtuals": ["cxx"]}}
    libc = {"hash": "l", "parameters": {"deptypes": ["link"], "virtuals": ["libc"]}}
    tool = {"name": "wsclean", "version": version, "dependencies": [compiler, libc]}
    return json.dumps(
        {
            "roots": [{"hash": "w", "spec": f"wsclean@{version}"}],
            "concrete_specs": {
                "w": {**tool, "arch": arch},
                "g": {"name": "gcc", "version": "11.5.0", "arch": arch, "external": {}},
                "l": {"name": "glibc", "version": "2.34", "arch": arch, "external": {"path": "/"}},
            },
        }
    )


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Put a fake Spack on PATH, and return its directory."""
    directory = tmp_path / "fake spack"
    _executable(directory / "spack", _FAKE_SPACK)
    _executable(directory / "wsclean", _WORKING)
    (directory / "lock.json").write_text(_lock("3.6"))
    monkeypatch.setenv("PATH", f"{directory}:{os.environ['PATH']}")
    monkeypatch.setenv("FROM_CALLER", "1")
    return directory


def _invoke(*args: object):
    return CliRunner().invoke(cli.main, ["spack", *map(str, args)])


def test_every_spec_has_the_version_of_the_image():
    """The cab describes one version of a tool, whichever way it is installed."""
    specs = {
        key: (entry["spack"]["spec"], entry["build"]["version"])
        for key, entry in images.manifest["images"].items()
        if "spack" in entry
    }
    assert "WSCLEAN" in specs
    for key, (spec, version) in specs.items():
        assert spec.partition("@")[2].split()[0] == version.split("-")[0], key


def test_export_prints_a_spack_yaml_without_spack(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    site = tmp_path / "site.yaml"
    site.write_text("packages: {}\n")
    result = _invoke("export", "WSCLEAN", "--site", site)
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(result.output)["spack"] == {
        "include": [str(site)],
        "specs": ["wsclean@3.6"],
        "view": "./view",
        "concretizer": {"unify": True},
    }


@pytest.mark.parametrize(
    ("key", "message"), [("NOPE", "no 'NOPE' in images.yaml"), ("SIMMS", "has no Spack package")]
)
def test_export_and_build_refuse_a_tool_without_a_spec(tmp_path, fake, key, message):
    for args in (["export", key], ["build", key, "--root", tmp_path / "root"]):
        result = _invoke(*args)
        assert result.exit_code == 1
        assert message in result.output
    assert not (tmp_path / "root").exists()


def test_build_records_the_environment(tmp_path, fake):
    result = _invoke("build", "WSCLEAN", "--root", tmp_path / "root")
    assert result.exit_code == 0, result.output
    assert "No --site" in result.output

    directory = environments.locate(tmp_path / "root", "WSCLEAN")
    environment = environments.load(directory)
    environment.check()
    assert environment.find_command("wsclean") == str(directory / "view/bin/wsclean")
    assert environment.set == {"OPENBLAS_NUM_THREADS": "1"}
    assert environment.prepend == {"PATH": (str(directory / "view/bin"),)}
    assert "PYTHONPATH" in environment.unset
    assert environment.software == {
        "name": "wsclean",
        "version": "3.6",
        "dag_hash": "w",
        "target": "x86_64_v3",
        "compilers": ["gcc@11.5.0"],
        "externals": ["glibc@2.34"],
    }


def test_build_again_installs_nothing(tmp_path, fake):
    for _ in range(2):
        assert _invoke("build", "WSCLEAN", "--root", tmp_path).exit_code == 0
    assert (fake / "calls").read_text().count("install --only-concrete") == 1
    assert len(list((tmp_path / "WSCLEAN").iterdir())) == 2  # one build, and `current`


def test_an_update_keeps_the_old_build(tmp_path, fake):
    assert _invoke("build", "WSCLEAN", "--root", tmp_path).exit_code == 0
    old = environments.locate(tmp_path, "WSCLEAN")
    (fake / "lock.json").write_text(_lock("3.6.1"))
    assert _invoke("build", "WSCLEAN", "--root", tmp_path).exit_code == 0

    new = environments.locate(tmp_path, "WSCLEAN")
    assert new != old
    assert environments.load(new).software["version"] == "3.6.1"
    environments.load(old).check()


def test_a_tool_that_does_not_start_never_becomes_current(tmp_path, fake):
    assert _invoke("build", "WSCLEAN", "--root", tmp_path).exit_code == 0
    working = environments.locate(tmp_path, "WSCLEAN")
    (fake / "lock.json").write_text(_lock("3.6.1"))
    _executable(fake / "wsclean", "#!/bin/sh\necho 'libcasa: not found' >&2\nexit 127\n")

    result = _invoke("build", "WSCLEAN", "--root", tmp_path)
    assert result.exit_code == 1
    assert "libcasa: not found" in result.output
    assert environments.locate(tmp_path, "WSCLEAN") == working
    assert len(list((tmp_path / "WSCLEAN").glob("*/environment.json"))) == 2  # `current` is one


def test_a_failed_install_can_be_repeated(tmp_path, fake):
    (fake / "broken-install").touch()
    result = _invoke("build", "WSCLEAN", "--root", tmp_path)
    assert result.exit_code == 1
    assert "failed" in result.output
    assert not (tmp_path / "WSCLEAN/current").exists()

    (fake / "broken-install").unlink()
    assert _invoke("build", "WSCLEAN", "--root", tmp_path).exit_code == 0
    environments.load(environments.locate(tmp_path, "WSCLEAN")).check()


def test_paths_are_never_run_as_shell_code(tmp_path, fake):
    root = tmp_path / "a $(touch injected) ; touch injected '"
    result = _invoke("build", "WSCLEAN", "--root", root)
    assert result.exit_code == 0, result.output
    assert environments.load(environments.locate(root, "WSCLEAN")).find_command("wsclean")
    assert not list(tmp_path.rglob("injected"))
    assert not Path("injected").exists()


def test_build_needs_spack(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    result = _invoke("build", "WSCLEAN", "--root", tmp_path / "root")
    assert result.exit_code == 1
    assert "spack is not on PATH" in result.output


@pytest.fixture
def modules(tmp_path, monkeypatch):
    """Use a profile with a fake `module`, and return the prefix of its WSClean."""
    prefix = tmp_path / "store/wsclean"
    _executable(prefix / "bin/wsclean", _WORKING)
    profile = tmp_path / "profile"
    profile.write_text(_FAKE_PROFILE.replace("@PREFIX@", str(prefix)))
    monkeypatch.setattr(_spack, "_PROFILE", str(profile))
    monkeypatch.setenv("MODULEPATH", "/site")
    monkeypatch.setenv("FROM_CALLER", "1")
    monkeypatch.delenv("LOADEDMODULES", raising=False)
    return prefix


def test_capture_records_modules_in_order(tmp_path, modules):
    specs = [{"hash": h, **s} for h, s in json.loads(_lock("3.6"))["concrete_specs"].items()]
    (modules / ".spack").mkdir()
    (modules / ".spack/spec.json").write_text(json.dumps({"spec": {"nodes": specs}}))

    args = ("capture", "WSCLEAN", "--root", tmp_path / "root", "--module", "meta/1")
    result = _invoke(*args, "--module", "wsclean")
    assert result.exit_code == 0, result.output
    environment = environments.load(environments.locate(tmp_path / "root", "WSCLEAN"))
    environment.check()
    assert environment.kind == "modules"
    assert environment.modules == ("meta/1", "wsclean/3.6")
    assert environment.set == {"OPENBLAS_NUM_THREADS": "1"}
    assert environment.prepend == {"PATH": (f"{modules}/bin",), "PYTHONPATH": ("/modules/python",)}
    assert environment.software["version"] == "3.6"
    assert environment.software["target"] == "x86_64_v3"

    # The same modules again are the same environment.
    assert _invoke(*args, "--module", "wsclean").exit_code == 0
    assert len(list((tmp_path / "root/WSCLEAN").iterdir())) == 2


def test_capture_works_for_a_tool_that_spack_did_not_install(tmp_path, modules):
    args = ("--root", tmp_path / "root", "--module", "meta/1", "--module", "wsclean")
    result = _invoke("capture", "WSCLEAN", *args)
    assert result.exit_code == 0, result.output
    assert "not a Spack package" in result.output


def test_a_record_that_cannot_be_read_is_never_saved(tmp_path, modules):
    profile = Path(_spack._PROFILE)
    with_line_break = """OPENBLAS_NUM_THREADS=1 NOTE=$'two\\nlines'"""
    profile.write_text(profile.read_text().replace("OPENBLAS_NUM_THREADS=1", with_line_break))
    args = ("--root", tmp_path / "root", "--module", "meta/1", "--module", "wsclean")
    result = _invoke("capture", "WSCLEAN", *args)
    assert result.exit_code == 1
    assert "NOTE must be printable text" in result.output
    assert not (tmp_path / "root").exists()


@pytest.mark.parametrize(
    ("key", "names", "message"),
    [
        ("WSCLEAN", ["wsclean"], "no wsclean"),  # without the module that has its path
        ("WSCLEAN", ["meta/1"], "has no 'wsclean'"),
        ("WSCLEAN", ["--help"], "is not the name of a module"),
        ("WSCLEAN", ["a;b"], "is not the name of a module"),
        ("SIMMS_CLASSIC", ["meta/1"], "has no `cmd`"),
    ],
)
def test_capture_refuses_and_writes_nothing(tmp_path, modules, key, names, message):
    options = [option for name in names for option in ("--module", name)]
    result = _invoke("capture", key, "--root", tmp_path / "root", *options)
    assert result.exit_code == 1
    assert message in result.output
    assert not (tmp_path / "root").exists()


def test_capture_refuses_a_shell_with_loaded_modules(tmp_path, modules, monkeypatch):
    monkeypatch.setenv("LOADEDMODULES", "meta/0")
    result = _invoke("capture", "WSCLEAN", "--root", tmp_path / "root", "--module", "wsclean")
    assert result.exit_code == 1
    assert "module purge" in result.output


def test_capture_needs_a_module_command(tmp_path, modules):
    Path(_spack._PROFILE).write_text("")
    result = _invoke("capture", "WSCLEAN", "--root", tmp_path / "root", "--module", "wsclean")
    assert result.exit_code == 1
    assert "there is no module command here" in result.output


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        # A list that was not there is a search path if its name says so.
        ({}, {"LD_LIBRARY_PATH": "/a:/b"}, ({}, {"LD_LIBRARY_PATH": ("/a", "/b")}, [])),
        ({}, {"DATADIR": "/a"}, ({"DATADIR": "/a"}, {}, [])),
        ({"DIRS": "/a"}, {"DIRS": "/b:/a"}, ({}, {"DIRS": ("/b",)}, [])),
        # Host entries are never recorded, even if they moved or come first.
        ({"PATH": "/x:/y"}, {"PATH": "/t:/y:/x"}, ({}, {"PATH": ("/t",)}, [])),
        ({"PATH": "/x"}, {"PATH": "/x:/t:/t"}, ({}, {"PATH": ("/t",)}, [])),
        ({"A": "1", "B": "1"}, {"A": "2"}, ({"A": "2"}, {}, ["B"])),
        ({"SHLVL": "1"}, {"SPACK_ENV": "/e", "LOADEDMODULES": "m", "_": "x"}, ({}, {}, [])),
    ],
)
def test_changes(before, after, expected):
    assert _spack._changes(before, after) == expected


def test_software_reads_a_target_with_cpu_features():
    """Spack writes one if the target is not generic, such as `skylake`."""
    spec = {"hash": "a", "name": "n", "version": "1", "arch": {"target": {"name": "skylake"}}}
    assert _spack._software([spec], "a")["target"] == "skylake"
