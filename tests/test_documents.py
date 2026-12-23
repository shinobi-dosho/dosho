"""The documents are the cabs now, so these check what that means.

Until the Python definitions were deleted there were two independent
descriptions of every cab and a gate comparing them, which is what made the
migration safe (see `docs/design_data_registry.md` §4.6). There is one
description now. Nothing here can prove a document *right* -- there is nothing
left to be right against -- so these check the things that are still
checkable: that every document loads, that the index and the documents agree
about what exists, and that the properties a cab needs in order to work at all
survive the load.
"""

from __future__ import annotations

import inspect
import pathlib

import pytest

import dosho
import dosho.cabs as C
from dosho.registry import _DOCUMENT_DIR, _index
from dosho.validation import CabSpec, describe_cab

DOCUMENTS = sorted(_DOCUMENT_DIR.glob("*.yaml"))


def test_there_are_documents():
    assert len(DOCUMENTS) > 40, "the document directory looks empty or misnamed"


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda p: p.stem)
def test_every_document_loads_into_a_definition(path: pathlib.Path):
    cab = dosho.get(path.stem)
    assert isinstance(cab, CabSpec)
    assert cab.name == path.stem
    assert describe_cab(cab).command


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda p: p.stem)
def test_every_document_resolves_its_image(path: pathlib.Path):
    """A document names its image by manifest key so a deployment can override
    it. If the key is missing from the manifest it survives the load as a bare
    word and fails much later, at pull time, in a container runtime.
    """
    cab = describe_cab(dosho.get(path.stem))
    if path.stem == "wsclean-normalize-stokes-i":
        # This explicit host CLI is selected with backend=native, without a tool image.
        assert cab.image is None
        assert dosho.get(path.stem).document["cache"] is False
        return
    assert "/" in cab.image or ":" in cab.image, f"{cab.image!r} looks like an unresolved key"


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda p: p.stem)
def test_every_declared_input_has_a_dtype(path: pathlib.Path):
    """`dtype` is the one field the loader cannot reconstruct from anything
    else, and it silently defaults to `str`. A document that lost one would
    load fine and mistype the parameter.
    """
    from dosho.registry import loader_options
    from dosho.validation.compiler import load_file

    body = load_file(path, **loader_options())[path.stem].document
    for section in ("inputs", "outputs"):
        for name, spec in (body.get(section) or {}).items():
            assert spec.get("dtype"), f"{path.stem}.{section}.{name} has no dtype"


def test_index_and_documents_agree():
    """Each is the other's check: a document with no entry is unreachable by
    name, and an entry with no document resolves to a missing file at import.
    """
    indexed = {name for name, e in _index().items() if "document" in e}
    on_disk = {p.stem for p in DOCUMENTS}
    assert indexed == on_disk


def test_every_index_entry_resolves():
    """Both kinds, through the attribute the index claims `dosho.cabs` exports
    -- which is the only place that mapping is written down now.
    """
    for name, entry in _index().items():
        obj = getattr(C, entry["attr"])
        assert isinstance(obj, CabSpec) or inspect.isfunction(obj), (
            f"{name} -> {entry['attr']} is {type(obj).__name__}"
        )


def test_pysteps_are_still_python():
    """The half that is not documents, and cannot be: a pystep is a function."""
    pysteps = [n for n, e in _index().items() if "document" not in e]
    assert len(pysteps) > 60
    assert all(inspect.isfunction(dosho.get(n)) for n in pysteps)


def test_pattern_cabs_kept_their_patterns():
    """The last thing the dialect learned to carry, and the easiest to lose
    silently: a cab without its patterns rejects every dynamic parameter.
    """
    for name in ("cubical", "quartical", "wsclean"):
        cab = describe_cab(dosho.get(name))
        assert cab.input_patterns or cab.output_patterns, f"{name} lost its patterns"
    cubical = describe_cab(dosho.get("cubical"))
    assert any(pattern.matches("g1-solvable") is not None for pattern in cubical.input_patterns)


def test_cubical_tbb_reuses_the_legacy_schema_with_a_separate_image():
    legacy = dosho.get("cubical")
    tbb = dosho.get("cubical-tbb")
    assert C.cubical_tbb is tbb
    assert describe_cab(legacy).image == "ghcr.io/shinobi-dosho/cubical:1.6.4-multiarch3-d0.1.0"
    assert describe_cab(tbb).image == (
        "ghcr.io/shinobi-dosho/cubical-tbb:1.6.4-ddfacet1-multiarch-d0.1.0"
    )
    assert {k: v for k, v in legacy.document.items() if k not in ("image", "info")} == {
        k: v for k, v in tbb.document.items() if k not in ("image", "info")
    }
