Strict MeasurementSet contracts
===============================

An ``MSv2`` port declares a Measurement Set that shinobi plans, snapshots and
checks around execution. A legacy ``MS`` port supplies path handling only.
The strict set is maintained in ``tests/test_dataset_contracts.py``; adding a
new strict cab requires recording its exact access contract there.

The repository's ``examples/strict_ms_pipeline.py`` is a small native-MS
conformance recipe for the annotation work tracked in dosho issue 79. It
creates an MS with Simms, populates DATA from a point source, saves flags,
runs tricolour, restores the saved flags, reads a scalar summary in a custom
Python step, and images the result with WSClean. Every MS input and output is
typed ``MSv2``, including the Python reader and WSClean's list input.

.. list-table:: Declared access in the example
   :header-rows: 1
   :widths: 25 75

   * - Step
     - Contract
   * - Simms telsim
     - Create a new MS; an existing target is refused without explicit overwrite.
   * - Simms skysim
     - Create or replace the selected visibility column (DATA by default), with
       schema-change permission and a required column postcondition.
   * - Flag backup
     - Exclusively reserve the MS for reading FLAG and FLAG_ROW; own and preserve
       the external flag-version history, blocking concurrent MS access.
   * - Tricolour
     - Read the selected visibility column; write FLAG, leaving FLAG_ROW unchanged.
   * - Flag restore
     - Read the selected saved version; write FLAG and FLAG_ROW in the MS.
   * - Python summary
     - Read UVW, DATA and FLAG, returning dimensions and counts as scalar data.
   * - WSClean
     - Conservative whole-dataset read/write access, with schema-change permission.

Simms CLI cabs
--------------

``dosho.get("simms-telsim")`` and ``dosho.get("simms-skysim")`` return
declarative binary cabs running ``simms telsim`` and ``simms skysim`` inside
the configured ``SIMMS`` image. Neither imports Simms on the launcher nor
captures a Python adapter for a detached worker. Both retain their strict
``MSv2`` contracts and same-named ``ms`` passthrough output.

The normal recipe interface supplies all simulation controls:

.. code-block:: python

   recipe.add_step(
       "create", dosho.get("simms-telsim"),
       ms=InputRef(field="ms"), telescope="meerkat",
       starttime="2024-03-14T06:15:10", ntime=4, nchan=8,
   )
   recipe.add_step(
       "populate", dosho.get("simms-skysim"),
       ms=OutputRef(step="create", field="ms"), ascii_sky="sky.txt",
       column="DATA", sefd=551, seed=20261023, row_chunks=128, nworkers=1,
   )

``seed``, ``row_chunks`` and ``nworkers`` become ``--seed``, ``--row-chunks``
and ``--nworkers``. Reproducing thermal noise requires holding all three
fixed. The telescope creator retains its distinct upstream ``rowchunks``
input and ``--rowchunks`` spelling. List options such as ``subarray_range``
and ``fits_spi`` repeat their CLI flag for each value.

Import these definitions with ``from dosho.cabs import skysim, telsim`` or
``from dosho.cabs.simms import skysim, telsim``. ``simms-primary-beam`` uses a
Python adapter.

Two boolean controls follow the CLI's paired switches: set
``no_polarisation=True`` for Stokes I only, or ``no_do_wstacking=True`` to
disable w-stacking. Both default to false, preserving Simms' enabled
defaults. Simms uses its root CLI's default INFO logging.

The standard frozen-worker route needs no Simms code roots. Strict MSv2
submission still requires the framework's site-issued shared-storage
qualification and container runtime on the workers. Catalogue regression
tests freeze both cabs and exercise worker preparation and submission with
test storage evidence and a fake ``sbatch``; this does not qualify a physical
Slurm cluster. The opt-in native test also creates two independent MeerKAT
MSs in the configured container and compares their seeded DATA arrays
exactly, then checks that a changed seed gives different data:

.. code-block:: console

   DOSHO_NATIVE_DATASET_CONTRACTS=1 python -m pytest -q \
     tests/test_native_dataset_contracts.py::test_native_simms_cli_seeded_noise_is_reproducible

WSClean
-------

The general ``wsclean`` cab is deliberately a writer even for dirty imaging:
other modes update MODEL_DATA or create IMAGING_WEIGHT. Naming either under ``create`` would
incorrectly require it after every invocation. The whole-dataset contract
covers reads of the selected visibility column, flags, weights, UVW and
metadata, as well as those mode-dependent writes. The cab selects DATA by
default and exposes the real ``-data-column`` switch as ``column``.

``wsclean-readonly`` instead fixes native write-enabling controls off and
requires external reorder scratch. It declares strict READ access, with no
MS passthrough output. See :doc:`read_only_access` for this variant and the
guarded DDFacet/QuartiCal profiles.

CubiCal
-------

``cubical`` is strict for the same reason and with the same shape of
contract, so a simulation can be calibrated in the recipe that made it
(telsim, skysim, cubical, wsclean on one MS). It reads ``data-column`` and
``weight-column``, writes ``out-column`` (CORRECTED_DATA by default) in every
mode but solve-only, optionally writes ``out-model-column`` and
``out-weight-column``, can remove and re-add columns under
``out-reinit-column``, and by default inserts BITFLAG and BITFLAG_ROW into an
MS that lacks them and saves FLAG, FLAG_ROW and the BITFLAG bits. Which of
those happen depends on options a static list cannot follow, and naming any
under ``create`` would require it after every run, so the contract is a
whole-dataset write with schema-change permission. Its gain tables and plots
go to ``out-dir``, not into the MS. The MS comes back as the ``data_ms``
output, named like the input it echoes. Wire downstream steps to
``calibrate.data_ms``.

The ``cubical-tbb`` cab exposes the same inputs, outputs and MS contract,
with a separate image based on DDFacet 1.0.0.0. It supports CPU Montblanc
sky-model prediction, DDFacet DicoModel prediction and TBB solver threading
on AMD64. ARM64 uses CubiCal's single-thread solver fallback when Numba has
no TBB threading backend. Both use the Ubuntu casacore measures data for
leap seconds.

``cubical`` is deprecated and will soon be replaced by ``cubical-tbb``. To
keep using the original cab or any of its existing versions or image tags,
pin your current or an earlier version of Stimela and Dosho. The old cab
continues to resolve its Python 3.9 image in this release.

When migrating a Stimela-classic recipe to the new container, its CubiCal
``run.py`` needs an explicit ``sol-jones`` value, or the wrapper's parset-only
fallback needs to use ``configparser.ConfigParser``. Python 3.12 removed the
older ``SafeConfigParser`` name used by that fallback.

Native qualification
~~~~~~~~~~~~~~~~~~~~

After building the candidate image, use a disposable working directory and
create a small simulated four-correlation MS with Simms 3.0.2. The following
commands assume Docker and the AMD64 platform. Set ``--platform linux/arm64``
for the candidate image on an ARM64 host or with QEMU available.

.. code-block:: console

   docker run --rm --user "$(id -u):$(id -g)" -e HOME=/work \
     -e NUMBA_CACHE_DIR=/work/numba -v "$PWD:/work" -w /work \
     ghcr.io/shinobi-dosho/simms:3.0.2-multiarch1-d0.1.0 simms telsim \
     --telescope meerkat --subarray-range 0,15 \
     --direction J2000,0h24m20s,-30d12m33s \
     --starttime 2024-03-14T06:15:10 --ntime 4 --nchan 8 \
     --correlations XX,XY,YX,YY --nworkers 1 input.ms

Copy ``scripts/qualify_cubical_tbb.py`` from the Dosho checkout into the
working directory. The script creates a new directory for its MS copies,
calibration products and logs. It seeds a point source, runs both prediction
engines with parallactic-angle rotation, checks visibility amplitudes against
the sky models, and checks that gain products were written.

.. code-block:: console

   docker run --rm --user "$(id -u):$(id -g)" --shm-size=2g \
     -e HOME=/work -e NUMBA_CACHE_DIR=/work/numba -e OPENBLAS_NUM_THREADS=1 \
     -e OMP_NUM_THREADS=2 -e TF_NUM_INTRAOP_THREADS=2 -e TF_NUM_INTEROP_THREADS=2 \
     -v "$PWD:/work" -w /work \
     ghcr.io/shinobi-dosho/cubical-tbb:1.6.4-ddfacet1-multiarch-d0.1.0 \
     python qualify_cubical_tbb.py input.ms qualification

For ARM64 emulation, a four-antenna, two-time, two-channel fixture limits
runtime. The qualification disables CubiCal memory logging because newer
psutil can misidentify the emulated parent process as a reused PID. On
ARM64, use ``--threads 1``; the script gives Montblanc a dedicated I/O worker
so it can run two OpenMP threads independently of the solver fallback. The
packaged casacore measures data on that platform lacks the
optional IERS Earth-axis tables, so casacore may report reduced precision
for Earth orientation corrections; the leap-second table and real UTC
parallactic-angle conversion are checked on both platforms.

Run the example
---------------

Use a Python 3.11 driver and install Shinobi with its MS and FITS inspectors::

    pip install "stimela-ninja[ms,fits]>=0.2.0b1"

See :doc:`../installation` for installation options. The qualified container
boundary is Simms 3.0.2, tricolour 0.2.1, MSUtils 3.1.0 and WSClean 3.6/IDG,
resolved through ``images.yaml``. Import tool packages inside the running
container; cab loading never imports their schema-generation code.

Prepare these two small input files in a fresh output directory:

.. code-block:: text
   :caption: sky.txt

   #format: name ra dec stokes_i
   centre 0h24m20s -30d12m33s 1

.. code-block:: yaml
   :caption: flags.yaml

   strategies:
     - name: zeros
       task: flag_nans_zeros

The short flagging configuration tests flag mutation and restoration; it is
not a scientific RFI strategy. The four-correlation point source has zero
cross-hands, giving the flagger a deterministic signal to flag. Tricolour's
noninteractive progress timer can add about five minutes to a small run.

.. code-block:: console

   ninja --backend docker run examples/strict_ms_pipeline.py:pipeline \
     --ms simulation.ms --sky sky.txt --flag-config flags.yaml

The result contains the strict MS path, the scalar summary, and an image
product family. Choose its member with
``image.select(time=0, frequency=0, polarization="I", component="real")``.
The custom reader lives in ``examples/strict_ms_summary.py`` so the container
loads its function without also constructing the host-side recipe.
Use fresh output directories for qualification. Explicit overwrite of the
simulation step destroys its existing target and invalidates downstream cache
entries; it is not an instruction to preserve an old observation.

Conformance tests
-----------------

Static tests reject path-only MS ports and check the access-hazard ordering,
including backup before flagging and saved-version production before restore.
The opt-in native suite creates its own disposable MS and executes the
production contracts without weakening them:

.. code-block:: console

   DOSHO_NATIVE_DATASET_CONTRACTS=1 \
     python -m pytest -q tests/test_native_dataset_contracts.py

The driver needs ``python-casacore`` and ``numpy`` in addition to the locked
development dependencies and explicit Shinobi adapter. The suite checks the
populated visibility values, restored flags, emitted model FITS file and captured image. Negative
cases refuse an existing creation target and deliberately give skysim an
incomplete column declaration: conformance must fail and restore the original
DATA before that invocation can count as evidence.

This example qualifies ordinary local MSv2 execution. Shinobi also supports
bounded atomic read-only MSv2 scatter in flat recipes with disjoint output
and scratch writes. Dataset WRITE/CREATE scatter, nested strict recipes,
Kubernetes and Slurm step backends remain unavailable. Frozen whole-workflow
offload has its separate storage and runtime qualification. This example
does not establish MSv4 adapters, the wider
Paper I backend/scatter evaluation, scientific calibration convergence, or
the deferred WSClean restoration/facet interfaces.

.. literalinclude:: ../../examples/strict_ms_pipeline.py
   :language: python

.. literalinclude:: ../../examples/strict_ms_summary.py
   :language: python

DDFacet
-------

``ddfacet`` requires an explicit list of ``MSv2`` paths, including when a
parset is supplied, and declares a conservative whole-dataset write with
schema-change permission. Prediction and saved imaging weights can create
or update MAIN columns; a column is not
required after every Dirty or Clean invocation. The contract therefore does
not promise a particular prediction or weight column. Text-file MS lists,
globs and DDFacet's ``//D``/``//F`` suffix syntax cannot identify the declared
dataset closure; use explicit paths with ``selection_ddid`` and
``selection_field`` instead.

``ddfacet-readonly`` retains those explicit dataset paths and scratch controls,
limits the allowed imaging modes, and disables prediction and stored imaging
weights. It declares strict READ access; see :doc:`read_only_access`.

Scratch writes have concrete defaults in the working directory:
``.ddfacet-cache``, ``.ddfacet-wisdom`` and ``.ddfacet-montblanc.log``. These
are declared scratch destinations and are not an implicit cache next to an
input MS or an undeclared FFTW directory under the user's home. Relative
scratch stays inside an isolated working directory when that execution
policy is enabled. Absolute destinations can be supplied explicitly and are
subject to the same ownership and MS-overlap checks.

Use ``data_cache_dir`` to set DDFacet's ``--Cache-Dir``,
``cache_dir_wisdom_fftw`` for FFTW wisdom and ``montblanc_log_file`` for the
Montblanc log. All three scratch fields require concrete values; ``None``
would restore an implicit write location the contained lifecycle cannot prove.

The MS boundary and scratch declarations cover ordinary single-MS imaging.
Multi-MS, beam and runtime product-selection workflows need separate
qualification.

The opt-in native tests copy a fixture MS and check Dirty/Clean imaging,
saved imaging weights, Clean prediction, captured FITS products, cache reuse
and regeneration after a missing product. Set
``DOSHO_OUTPUT_FAMILY_TEST_MS`` to the fixture and optionally
``DOSHO_IMAGE_DDFACET`` to a local image. The driver needs ``python-casacore``.
For Apptainer, run:

.. code-block:: console

   DOSHO_OUTPUT_FAMILY_TEST_BACKEND=apptainer \
     python -m pytest -q tests/test_native_output_families.py -k ddfacet
