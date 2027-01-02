"""Emit a Dosho cab document for a two-channel ArrayPact observation.

Run with the Dosho validation extra, ArrayPact and ArrayPact Radio installed.
The execution environment needs astropy for FITS and casacore for MSv2.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import arraypact as ap
import arraypact_radio as apr

from dosho import define_cab
from dosho.validation import CabSpec, ParamMeta

_TOOL = Path(__file__).resolve().with_name("arraypact_tool.py")
_POSITIONAL = ParamMeta(positional=True)
_REPORT = ("File", True, None, ParamMeta(positional=True, write_path=True))
_ARTIFACT = ("File", False, None, ParamMeta(implicit="{report}"))


def _contract(phase, field, reader, reference_reader, frame, **selection):
    @ap.dataset
    class Channels:
        frequency = apr.Frequency(source="nu", frame=frame, order="increasing")

    bundle = ap.bundle(observation=Channels, reference=Channels)
    refs = ap.Refs(bundle)
    aligned = bundle.share(centres=(refs.observation.frequency, refs.reference.frequency))
    return {
        "phase": phase,
        "ports": {
            "observation": {"field": field, "reader": reader, **selection},
            "reference": {"field": "reference", "reader": reference_reader},
        },
        "bundle": json.loads(aligned.to_json()),
    }


def _reference(reader):
    if reader == "fits":
        field = ("FITSImage", True, None, ParamMeta(pass_to_command=False, writable=False))
        return field, [{"field": "reference", "mode": "read"}]
    if reader == "xarray":
        return ("xarray.Dataset", True, None, ParamMeta(pass_to_command=False)), []
    raise ValueError("reference_reader must be 'fits' or 'xarray'")


def _invocation(*args: str) -> tuple:
    # Each path is its own argv token, including for checkouts with spaces.
    return (
        "List[str]",
        False,
        None,
        ParamMeta(
            positional_head=True,
            repeat_as_tokens=True,
            implicit=[sys.executable, str(_TOOL), *args],
        ),
    )


def writer(*, frame: str = "LSRK", reference_reader: str = "fits") -> CabSpec:
    """Increment the image pixels and optionally shift its second channel in Hz."""
    reference, reads = _reference(reference_reader)
    return define_cab(
        "channel-writer",
        "env",
        None,
        {
            "invocation": _invocation("write"),
            "file": ("FITSImage", True, None, _POSITIONAL),
            "shift_hz": ("float", False, 0.0, _POSITIONAL),
            "reference": reference,
        },
        outputs={"file": ("FITSImage", True, None)},
        input_mutability={"file": "mutable"},
        fits_accesses=[{"field": "file", "mode": "write"}, *reads],
        scientific_contracts=[_contract("output", "file", "fits", reference_reader, frame)],
    )


def reader(*, frame: str = "LSRK", reference_reader: str = "fits") -> CabSpec:
    """Record the checksum of the file actually opened by the downstream process."""
    reference, reads = _reference(reference_reader)
    return define_cab(
        "channel-reader",
        "env",
        None,
        {
            "invocation": _invocation("read"),
            "file": ("FITSImage", True, None, ParamMeta(positional=True, writable=False)),
            "reference": reference,
            "report": _REPORT,
        },
        outputs={"artifact": _ARTIFACT},
        fits_accesses=[{"field": "file", "mode": "read"}, *reads],
        scientific_contracts=[_contract("input", "file", "fits", reference_reader, frame)],
    )


def ms_reader(*, spw: int = 0, frame: str = "LSRK", reference_reader: str = "xarray") -> CabSpec:
    """Read one SPECTRAL_WINDOW row after validating it against a reference."""
    if type(spw) is not int or spw < 0:
        raise ValueError("spw must be a nonnegative integer")
    reference, reads = _reference(reference_reader)
    return define_cab(
        "channel-ms-reader",
        "env",
        None,
        {
            "invocation": _invocation("read-ms", str(spw)),
            "ms": ("MSv2", True, None, ParamMeta(positional=True, writable=False)),
            "reference": reference,
            "report": _REPORT,
        },
        outputs={"artifact": _ARTIFACT},
        dataset_accesses=[{"field": "ms", "mode": "read"}],
        fits_accesses=reads,
        scientific_contracts=[_contract("input", "ms", "msv2", reference_reader, frame, spw=spw)],
    )


if __name__ == "__main__":
    cabs = [writer(), reader(), ms_reader()]
    json.dump({"cabs": {cab.name: cab.document for cab in cabs}}, sys.stdout, indent=2)
    sys.stdout.write("\n")
