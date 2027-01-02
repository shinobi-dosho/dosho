"""Native commands used by the two-channel Dosho example cabs."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path: Path, shift_hz: float) -> dict:
    """Increment pixels and shift channel two of a primary, linear two-channel fixture."""
    from astropy import units as u
    from astropy.io import fits

    with fits.open(path, mode="update", memmap=False) as hdus:
        hdu = hdus[0]
        header = hdu.header
        (axis,) = (i for i in range(1, header["NAXIS"] + 1) if header.get(f"CTYPE{i}") == "FREQ")
        if header[f"NAXIS{axis}"] != 2 or header[f"CRPIX{axis}"] != 1:
            raise ValueError("expected a two-channel linear fixture referenced at pixel 1")
        delta = (shift_hz * u.Hz).to_value(u.Unit(header[f"CUNIT{axis}"]))
        header[f"CDELT{axis}"] += delta
        hdu.data[...] += 1
    return {"command": "write", "file_sha256": _sha256(path), "shift_hz": shift_hz}


def main(args: list[str]) -> None:
    """Write process observations to stdout and a reader's declared report file."""
    match args:
        case ["write", name, shift]:
            record = write(Path(name), float(shift))
        case ["read", name, report]:
            record = {"command": "read", "file_sha256": _sha256(Path(name))}
            Path(report).write_text(json.dumps(record) + "\n")
        case ["read-ms", spw, name, report]:
            from casacore.tables import table

            with table(f"{name}::SPECTRAL_WINDOW", ack=False) as subtable:
                centres = subtable.getcell("CHAN_FREQ", int(spw)).tolist()
            record = {"command": "read-ms", "spw": int(spw), "chan_freq": centres}
            Path(report).write_text(json.dumps(record) + "\n")
        case _:
            raise SystemExit(
                "expected write FILE SHIFT_HZ, read FILE REPORT, or read-ms SPW MS REPORT"
            )
    sys.stdout.write(json.dumps(record) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
