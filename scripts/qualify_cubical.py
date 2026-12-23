"""Run inside the DDFacet-based CubiCal image on a small simulated full-polarization MS.

The supplied MS is copied into a new working directory before any changes.
See docs/concepts/msv2_contracts.rst for the fixture and Docker invocation.
"""

import argparse
import os
import platform
import shutil
import subprocess
from pathlib import Path

import numpy as np
from astropy.io import fits
from casacore.tables import table
from Tigger.Models import ModelClasses, SkyModel


def run(*argv: str) -> None:
    subprocess.run(argv, check=True)


def prepare_ms(source: Path) -> None:
    shutil.copytree(source, "input.ms")
    with table("input.ms/FIELD", ack=False) as fields:
        ra, dec = fields.getcell("PHASE_DIR", 0).ravel()
    sky = SkyModel.Source(
        "centre", ModelClasses.Position(ra, dec), ModelClasses.Polarization(1, 0, 0, 0)
    )
    SkyModel.SkyModel(sky, ra0=ra, dec0=dec).save("sky.lsm.html")
    with table("input.ms", readonly=False, ack=False) as ms:
        data = ms.getcol("DATA")
        assert data.shape[-1] == 4
        rng = np.random.default_rng(124)
        data[:] = 0.005 * (rng.normal(size=data.shape) + 1j * rng.normal(size=data.shape))
        data[..., [0, 3]] += 1.0
        ms.putcol("DATA", data)
        for name in ("FLAG", "FLAG_ROW"):
            ms.putcol(name, np.zeros_like(ms.getcol(name)))
        for name in ("WEIGHT", "WEIGHT_SPECTRUM", "SIGMA", "SIGMA_SPECTRUM"):
            ms.putcol(name, np.ones_like(ms.getcol(name)))


def predict(
    name: str, model: str, threads: str, *extra: str, io_worker: bool = False
) -> np.ndarray:
    ms_path = f"{name}.ms"
    shutil.copytree("input.ms", ms_path)
    run(
        "gocubical",
        "--data-ms",
        ms_path,
        "--model-list",
        model,
        "--model-pa-rotate",
        "1",
        "--out-model-column",
        "MODEL_DATA",
        "--out-dir",
        name,
        "--out-plots",
        "0",
        "--out-casa-gaintables",
        "0",
        "--dist-ncpu",
        "2" if io_worker else "0",
        "--dist-nworker",
        "1" if io_worker else "0",
        "--dist-nthread",
        threads,
        "--dist-pin",
        "0",
        "--g-time-int",
        "0",
        "--g-freq-int",
        "0",
        "--g-max-prior-error",
        "1",
        "--g-max-post-error",
        "1",
        "--g-max-iter",
        "5",
        "--log-boring",
        "1",
        # Under QEMU psutil can misidentify the parent process as a reused PID.
        "--log-memory",
        "0",
        *extra,
    )
    assert list(Path(f"{name}.cc-out").glob("*-G-*.parmdb"))
    with table(ms_path, ack=False) as ms:
        predicted = ms.getcol("MODEL_DATA")
        assert np.isfinite(predicted).all()
        assert not ms.getcol("FLAG").all()
    return predicted


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ms", type=Path, help="Small simulated MS with XX,XY,YX,YY correlations")
    parser.add_argument("output", type=Path, help="New working directory for the qualification")
    parser.add_argument("--threads", default="2", help="Requested solver thread count")
    args = parser.parse_args()
    source = args.ms.resolve(strict=True)
    args.output.mkdir()
    os.chdir(args.output)
    prepare_ms(source)
    predicted = predict(
        "montblanc",
        "sky.lsm.html",
        args.threads,
        "--montblanc-threads",
        "2",
        "--montblanc-mem-budget",
        "128",
        # Keep Montblanc's OpenMP threads independent of the ARM64 solver fallback.
        io_worker=platform.machine() == "aarch64" or args.threads == "1",
    )
    np.testing.assert_allclose(np.abs(predicted[..., [0, 3]]), 1, atol=1e-3)
    np.testing.assert_allclose(np.abs(predicted[..., 1:3]), 0, atol=1e-3)
    shutil.copytree("input.ms", "imaging.ms")
    run(
        "DDF.py",
        "--Data-MS",
        "imaging.ms",
        "--Data-ColName",
        "DATA",
        "--Weight-ColName",
        "WEIGHT",
        "--Output-Name",
        "image",
        "--Output-Mode",
        "Clean",
        "--Image-NPix",
        "32",
        "--Image-Cell",
        "10",
        "--Parallel-NCPU",
        "1",
        "--Facets-NFacets",
        "1",
        "--Deconv-Mode",
        "HMP",
        "--HMP-Scales",
        "[0]",
        "--Deconv-MaxMajorIter",
        "1",
        "--Deconv-MaxMinorIter",
        "5",
        "--Cache-Dirty",
        "off",
        "--Cache-PSF",
        "off",
    )
    # Compare against the actual clean model, which has only a few minor-cycle
    # iterations. It is not expected to recover the entire input Jy yet.
    peak = float(np.nanmax(fits.getdata("image.app.model.fits")))
    assert peak > 0
    predicted = predict(
        "ddfacet",
        "image.DicoModel",
        args.threads,
        "--degridding-NProcess",
        "1",
        "--degridding-Nw",
        "1",
        "--degridding-MaxFacetSize",
        "2",
        "--degridding-NDegridBand",
        "0",
    )
    np.testing.assert_allclose(np.abs(predicted[..., [0, 3]]), peak, rtol=0.05, atol=0.01)
    print(f"CubiCal Montblanc and DDFacet predictions validated; clean model peak {peak:.6g} Jy")  # noqa: T201


if __name__ == "__main__":
    main()
