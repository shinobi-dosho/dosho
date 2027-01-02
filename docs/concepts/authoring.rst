Authoring tools in dosho
=========================

Why a separate cab registry
---------------------------

The original Stimela did the foundational work of cataloguing this
ecosystem's radio astronomy tools. cult-cargo and scabha made that catalogue
simpler to maintain and more accessible to pipeline authors. Dosho builds
on that work.

A separate registry lets Dosho maintain tool definitions against Shinobi's
execution model:

* **Explicit recipe wiring.** Shinobi connects recipe inputs and step outputs
  through typed references in Python. Cab definitions describe the inputs and
  products those connections depend on. Recipe expressions, aliases and
  automatic value propagation are deliberately left out.
* **Measurement Set and FITS contracts.** Definitions can declare which data a
  tool reads, changes or creates, including Measurement Set columns and
  families of FITS products. Shinobi uses these declarations to plan access,
  protect inputs and check results. A strict ``MSv2`` or ``FITSImage``
  declaration must retain its meaning throughout loading and execution.
  See :doc:`msv2_contracts` for the tools with strict Measurement Set support.
* **Deliberate limits on behaviour and artifacts.** Loading a cab never runs
  ``dynamic_schema`` code, imports a package to locate an include, or evaluates
  cross-step expressions. Strict contracts refuse unsupported dataset
  representations, conflicting read/write declarations, and products that
  violate their declared format or ownership rules. These limits are part of
  the tool definition and execution contract.

Dosho therefore maintains its own definitions with the declarations and
boundaries Shinobi needs. Cab documents use scabha's YAML
vocabulary. Static ``_include`` and ``_use`` composition is supported through
caller-supplied filesystem roots. See :doc:`validation` and
:doc:`../contributing` for the authoring rules.

Install ``dosho`` to read, compare, pin or serve tool definitions.
``dosho[validation]`` adds schema compilation and argv formatting.
``stimela-ninja`` adapts the definitions into runnable ``Cab`` and ``StepRef``
objects and executes them.

Two shapes: ``Cab`` and pystep
--------------------------------

A :class:`~shinobi.Cab` describes a standalone executable. Shinobi builds its
argument list and launches it as a subprocess; executable cabs use
``flavour="binary"``.

Python-package tools, such as ``casatasks.listobs`` and ``casaplotms.plotms``,
use ordinary functions marked with ``@dosho.pystep``. The decorator records
metadata and preserves the function signature and annotations. Shinobi
constructs a ``StepRef`` when a recipe uses the function.

A pystep is trusted Python code. Its
``ctx.import_func("<task>", "<package>")`` call imports the tool inside the
running container when the step executes. Cab loading reads static parameter
definitions; tool imports and function calls belong to step execution.

The two forms live in separate locations:

============  ==================================
Shape         Lives in
============  ==================================
``Cab``       ``dosho/documents/<name>.yaml``
pystep        ``dosho/cabs/<family>.py``
============  ==================================

The live inventory, with each tool's resolved image and
full schema, is the :doc:`cab catalog </reference/cabs>`.

Both are accepted directly by :meth:`Recipe.add_step
<shinobi.Recipe.add_step>`.

Defining a ``Cab``
--------------------

A cab is a document under ``dosho/documents/``, named after the tool.
The schema uses scabha's vocabulary: ``inputs``/``outputs`` with
``dtype``/``required``/``default``/``info``/``choices``, ``policies``,
``command`` and ``image``. Shinobi adds ``write_path``, ``mutable``,
``harvest`` and ``scratch``, covered below:

.. code-block:: yaml

    # dosho/documents/mytool.yaml
    cabs:
      mytool:
        command: mytool
        image: MYTOOL          # a manifest *key*, not a reference
        info: 'mytool: what it does (https://example.org/mytool)'
        inputs:
          data-ms:
            dtype: MS
            required: true
          out-name:
            dtype: str
            default: out
          prefix:
            dtype: str
            required: true
            nom_de_guerre: name    # the flag the tool really takes
            write_path: true
        outputs:
          image:
            dtype: File
            implicit: '{prefix}-image.fits'

Hyphenated or dotted parameter names are sanitised to valid pydantic
field names, so ``data-ms`` is set as ``data_ms=`` in Python while argv
still carries ``--data-ms``. Where the tool's real flag differs from the
parameter name outright, ``nom_de_guerre`` says so.

``Optional[X]``, or a ``None`` member in ``Union[...]``, accepts null at
whatever depth it appears: ``List[Optional[List[float]]]`` is a list whose
items may be null. Nullability is separate from ``required`` and
``default``, so ``required: true`` with ``Optional[int]`` must be supplied
but may be null. ``nullable: false`` conflicts with a top-level nullable
dtype, and ``string_pattern`` needs a plain ``str`` dtype. ``None`` means
null only inside ``Optional[...]`` or as a ``Union`` member; anywhere else,
such as a bare ``None`` dtype or ``List[None]``, it still means ``str``.

A null list item has no argv spelling, so a binary cab refuses to load if
an input it passes to the command line can hold one. Make the items
non-nullable, or set ``pass_to_command: false`` on an input the tool never
sees. Recipe input models and non-binary flavours are not affected.

``image:`` names a key in ``dosho/images.yaml`` rather than a reference,
which is what lets a deployment repoint it (see `Container images`_
below) without editing the document.

Four keys declare filesystem handling. Per parameter: ``write_path: true``
marks a path the tool *creates* (so a stale one from a previous run is
cleared before it trips the tool up), and ``mutable: true`` marks an
input the step rewrites in place. Per cab: ``harvest`` is a list of globs
rescued out of a sandboxed run, for products no output field can name,
and ``scratch`` a list of paths the tool needs mounted but that are never
rescued into your workspace -- caches, logs, wisdom files. See
``dosho/documents/ddfacet.yaml`` for both.

.. note::

   ``dosho`` authored its own cabs in Python until the documents replaced
   them. :func:`dosho.define_cab` is still supported and still tested --
   it builds a ``CabSpec`` from a flat ``{raw_name: (dtype, required,
   default)}`` dict -- so a downstream project can define cabs in Python
   without maintaining documents. It is simply not how this repository
   describes its own.

Scientific requirements across ports
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A cab's ``scientific_contracts`` list declares what its tool may consume
or publish. Each item names a ``phase`` (``input`` or ``output``), a
``bundle`` containing the JSON object produced by ArrayPact's
``Bundle.to_json()``, and ``ports`` binding each bundle member to a cab
``field`` and a ``reader``. A bundle with one member describes a single
port. A shared requirement in a multi-member bundle can also relate an
output to an input reference.

Use the ``fits`` reader for a FITS image and optionally select its zero-based
``hdu`` index. The ``msv2`` reader accepts a zero-based ``spw`` row of
SPECTRAL_WINDOW. Both selections default to zero. The ``xarray`` reader
accepts an in-memory Dataset, declared as ``dtype: xarray.Dataset`` with
``pass_to_command: false``. Keep the file access declarations alongside these
requirements. The writer below needs a FITS write on the target and a read
on the reference.

``examples/arraypact_cabs.py`` defines three native cabs using public
:func:`dosho.define_cab` and ArrayPact Radio. Generate the static catalogue
document from a checkout and inspect it with Dosho:

.. code-block:: console

   uv sync --locked --extra validation --group dev
   uv run --no-sync python examples/arraypact_cabs.py > channels.yaml
   uv run --no-sync dosho validate channels.yaml

The generated document points to the current interpreter and its companion
``examples/arraypact_tool.py``. Generate it on the worker's shared paths
when running on a cluster. Reading the generated document requires neither
ArrayPact nor Shinobi. For execution, use a Shinobi adapter that declares
support for version 1 of Dosho's scientific contract interface.

Supply separate target and reference images with two ordered channels at
100 and 101 MHz, in LSRK, on a linear FREQ axis referenced at pixel one.
The writer increments the target pixels and returns the same FITS field.
With ``shift_hz=10000``, it also moves the second centre to 101.01 MHz.
Both writes exit successfully at the process level and log the file digest.
The reader opens the resulting file and records its digest. The scientific
bundle requires both images' ordered centres to agree in common units.
Calling ``writer(frame="BARY")`` changes the required frame while preserving
the target and reference access declarations. The MS reader compares the
chosen spectral window to an in-memory Dataset with a ``nu`` coordinate,
``units``, and ``observer="LSRK"``.

Strict MeasurementSet contracts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``dtype: MS`` is a plain path. ``dtype: MSv2`` with a cab-level
``dataset_accesses`` list makes the cab *strict*: shinobi plans, claims,
snapshots and checks the MS around the step, from what the cab says it
reads and writes. ``msutils-flags-restore`` is the shape of a writer:

.. code-block:: yaml

    inputs:
      ms:
        dtype: MSv2
        required: true
        mutable: true
    outputs:
      ms:
        dtype: MSv2
    dataset_accesses:
      - field: ms
        mode: write
        columns:
          write: [FLAG, FLAG_ROW]

A reader (``wsclean-readonly``) declares ``mode: read`` and is neither
``mutable`` nor echoed as an output. A column chosen by a parameter is a
template over the cab's own input, as in tricolour's ``read:
["{data_column}"]``; ``columns`` left out means the whole dataset, which is
what a cab declares when the columns it touches depend on its options
(``wsclean``, ``cubical``). A writer's MSv2 output must have the same name as
the input it echoes: an MSv2 output with no matching input is read as a new
dataset to ``create``, which an existing MS refuses -- so ``cubical`` returns
its MS as ``data_ms``, not ``ms``. A strict MS cannot be handed to a
path-only cab in the same recipe, so only some cabs are strict --
``tests/test_dataset_contracts.py`` lists them. Convert a cab only when its
pipeline partners can be strict too, and record its exact contract there.

When writing a contract:

* Give a templated column's input the tool's own default; an unset value
  widens the access to the whole dataset. Leave out columns read only through
  an *optional* input: shinobi records reads but does not verify or schedule
  on them.
* A column under ``create`` must exist after every run. Where the tool only
  sometimes adds one (wsclean's MODEL_DATA, IMAGING_WEIGHT), leave
  ``columns`` unset and set ``allow_schema_change``.
* A ``List[MSv2]`` writer declares an explicit ``write`` and is not
  ``mutable``. Shinobi reads ``mutable`` or a same-name output as a write and
  refuses a read contract that contradicts it; an unrelated sidecar output
  does not make a reader a writer.
* Declare every table the tool changes: a standard subtable as its own access
  (aoflagger's HISTORY row), an opaque keyword-linked one through
  ``allow_subtable_change`` on the MAIN access (aoflagger's ``QUALITY_*``).

``msutils-flags-backup`` declares ``flagversions`` as a
``ProductFamily[DirectoryBundle]`` rooted at ``{ms}.flagversions`` beside
its MS. ``accept_existing: true`` preserves earlier versions and the shared
output orders backups even when their version names differ. This unrelated
output is paired with exclusive READ ownership (``exclusive: true``) of the associated MS, blocking
all concurrent access during history mutation. ``msutils-flags-delete`` uses
the same ownership rule. ``cache: false`` ensures each
invocation executes its requested history change. See shinobi's
`datasets documentation
<https://sninja.readthedocs.io/en/latest/concepts/datasets.html>`_
for the modes, the planner and the execution routes that support them.

Choices and CLI abbreviations
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A parameter can also carry ``choices`` and ``abbreviation``:

* ``choices`` narrows the built model's field to
  ``typing.Literal[*choices]``, so an out-of-set value fails real pydantic
  validation rather than only being documented in ``info`` text. Every
  field default must be a member of the set (or ``None``).
* ``abbreviation`` attaches a hint so ``sninja run`` can offer a
  single-dash short alias (``--long-flag/-xy``) alongside the generated
  long flag. It never changes the argv the tool itself receives -- that
  still uses ``nom_de_guerre``.

.. code-block:: yaml

    mode:
      dtype: str
      default: clean
      choices: [dirty, clean, predict]
    ascii-sky:
      dtype: File
      abbreviation: as

Dynamic per-instance parameter families
------------------------------------------

Some real tools have parameter names that depend on a caller-chosen
value, not a fixed field set -- CubiCal's ``g1-solvable``/``g-time-int``,
QuartiCal's ``K.time_interval``, one family per solvable-term name chosen
per pipeline call. Dosho's :class:`~dosho.validation.ParamPattern`
expresses this declaratively, as an ``input_patterns`` entry: a
hand-authored table of the real, known attrs (transcribed once from the
tool's own docs/template), plus a regex-matched wildcard segment for the
caller-chosen term name -- static data, never generated by
importing/executing the tool's own schema function.

.. code-block:: yaml

    input_patterns:
    - separator: '-'
      segments:
      - regex: .+?              # the caller-chosen term name
      - attrs:                  # the enumerable half, transcribed once
          solvable: {}
          time-int: {}
          dd-term:
            dtype: bool

See ``dosho/documents/cubical.yaml`` and ``quartical.yaml`` for the real
tables.

Shinobi mounts and protects a pattern attr as a path only when its dtype is
a bare path type such as ``File`` or ``Directory``. A wrapped one, like
``Optional[File]`` or ``List[File]``, is passed through but not mounted.
Keep a path attr's dtype bare: a null value for a pattern-matched name is
already left off the command line.

Dynamic output paths
----------------------

A scalar output whose path depends on inputs uses an ``implicit`` string
resolved by plain ``str.format`` against the step's validated inputs.
Dimensional FITS products use ``ProductFamily[FITSImage]`` with a static ``family``
declaration. WSClean's ``image``, ``dirty``, ``residual`` and ``model`` families
have ``time``, ``frequency``, ``polarization`` and ``component`` coordinates.
Its shared ``psf`` family has only ``time`` and ``frequency``. The defaults
are one channel, one interval, and Stokes I, matching WSClean 3.6.

WSClean's and DDFacet's FITS image families validate each observed member
against Shinobi's header-only image contract, including on cache reuse.
The execution/inspection environment needs its ``fits`` extra;
plain-file and directory-bundle families retain their separate contracts.

Every run returns a resolved collection of the products actually emitted
or explicitly reused.
Dirty imaging can leave ``model`` and ``residual`` empty; a singleton
frequency has no MFS member. Select MFS products from the corresponding
family:

.. code-block:: python

   # result is the executed WSClean step's result.
   image = result.outputs.image.select(
       time=0, frequency="mfs", polarization="Q", component="real"
   )
   psf = result.outputs.psf.select(time=0, frequency="mfs")

Use ``frequency=0`` for a single-channel image. Selection requires exactly
one matching member and fails when the requested product is absent or
ambiguous. ``source_list`` is an optional family without dimensions;
``source_list.select()`` returns its one file when ``-save-source-list``
actually emitted it.

Rules reproduce WSClean's suppression of singleton filename suffixes and
its ``-XY``/``-XYi`` real/imaginary pairing (YX is combined with XY).
Prediction and dry runs reserve no family products. Continuation rules
explicitly preserve and accept the existing model images that ``-continue``
reads before updating them. Output paths stay
inside the run's working directory, including any prefix subdirectory.
The prefix ``harvest`` glob also preserves supplementary products such as
weights and beams, without classifying them as one of these families.
Changing a family declaration or deleting a recorded member invalidates
the cache; an unchanged leftover file is not a newly produced member.

The filename and availability rules are transcribed from the pinned
`WSClean 3.6 filename implementation
<https://gitlab.com/aroffringa/wsclean/-/blob/v3.6/io/imagefilename.h>`_ and
`imaging implementation
<https://gitlab.com/aroffringa/wsclean/-/blob/v3.6/main/wsclean.cpp>`_. The
cab remains inert YAML data; these sources are never executed to load it.

Other product families use the same mechanism. DDFacet declares FITS
representations, flux scales and discovered saved cycles; its time, frequency
and Stokes axes stay inside a FITS cube. SoFiA declares catalogue formats,
moment products and cubelets discovered by source ID and product kind.

QuartiCal's ``gain_directory`` and killMS's ``solutions`` are
``ProductFamily[DirectoryBundle]``. Each captures one whole owned store with
no filename dimensions. Its internal chunks, group metadata and companion
files are inventoried together; losing any recorded child invalidates the
cache. Select the bundle and use its path when a downstream tool expects a
directory:

.. code-block:: python

   gain_store = quartical_result.outputs.gain_directory.select().path
   solutions_root = killms_result.outputs.solutions.select().path
   cubelet = sofia_result.outputs.cubelets.select(
       source=4, product="cube", format="fits"
   )
   restored = ddf_result.outputs.restored.select(
       representation="mean", flux_scale="apparent"
   )

killMS requires an explicit ``solutions_sols_dir`` outside the input MS.
The shared preflight rejects equal, nested or aliased overlapping trees
before running the tool, preserving the MS's separate caching and provenance.
QuartiCal's bundle declaration supports local stores; S3 stores and group
addresses are rejected rather than reported as local directories. See
:doc:`../audits/output_family_migration` for version and mode qualification.

Container images
-------------------

``dosho/images.yaml`` is the single source of truth linking each cab to
its container image: top-level ``metadata`` (registry, bundle version)
plus an ``images:`` map keyed by the name a document's ``image:`` field
uses. Each entry is either a ``ref:`` (an existing published image, used
verbatim) or a ``build:`` recipe, resolved to
``{registry}/{name}:{version}-{bundle_version}``. ``dosho/images.py``
loads the manifest and exposes each key as a module constant; bumping a
tool is editing one manifest entry.

``dosho`` builds these images itself -- see the ``dosho images`` CLI
(``list``/``build``/``push``/``build-keys``/``build-plan``/``verify``),
the ``dosho/cargo/`` Dockerfile tree, and the ``images.yml`` workflow.
Before merge, a maintainer comments ``/build-images`` on the PR; the workflow
waits for the PR's CI to pass and then builds and publishes the missing tags,
running ``main``'s workflow and CLI over the PR's manifest/cargo data only.
Pushes to ``main`` that touch the manifest or cargo build anything still
missing. ``CONTRIBUTING.md`` has the details. ``images-verify.yml`` checks
registry health each Monday.

Dev images
~~~~~~~~~~~~

Some tools are developed against their ``main`` branch rather than
waited on for a release. Those entries carry an optional ``dev:`` block
-- the same ``build:`` variables, overlaid, typically just a
``package: git+<repo>@main`` -- and ``dosho images build --dev <KEY>``
builds it. A dev image publishes to the *mutable* tag
``{registry}/{name}:dev``, deliberately outside the immutable
``{version}-{bundle_version}`` scheme and outside the release build
plan, so a dev push can never overwrite a release tag.
``metadata.dev_deps`` is appended to every dev build. Because the tag
moves, a consumer should pin the resulting *digest*, not the tag.
``dosho images build-keys --dev`` lists the keys that declare one.

A deployment can repoint any image without editing ``dosho``, via
(lowest to highest precedence) the manifest, a YAML file named by
``$DOSHO_IMAGES``, and per-tool ``$DOSHO_IMAGE_<KEY>`` environment
variables. Overrides are applied at import time, so set them *before* the
process starts.

An entry may also have a ``spack:`` block, for systems without containers. See
:doc:`environments`.

Registering a tool
--------------------------------------------------

``dosho/cab_index.yaml`` decides what exists. Every tool has an entry
giving its registered name, where its definition lives, and the attribute
``dosho.cabs`` exports it as:

.. code-block:: yaml

    wsclean:                        # a Cab: name, attr and file all agree
      attr: wsclean
      document: wsclean.yaml
    msutils-addcol:                 # ...but they need not
      attr: addcol
      document: msutils-addcol.yaml
    fitstoolz-header:               # a pystep: the module and the symbol in it
      attr: fitstoolz_header
      module: dosho.cabs.fitstoolz
      symbol: header

The index is maintained by hand, not generated: it was generated by
introspecting the Python definitions that the documents replaced,
deriving it from the documents would be circular, and ``attr`` is not
derivable from anything -- ``msutils-addcol`` is imported as ``addcol``,
and other tools differ this way too.

A pystep's definition sits in a module named for the *tool family*, one
decorated function per sub-command. The decorator takes the ``image``, and
declares which of the function's own path parameters it writes to:

.. code-block:: python

    # dosho/cabs/casatasks.py
    @dosho.pystep(image=images.CASA6, write_paths=["listfile"])
    def listobs(ctx, vis: Path, listfile: Path, ...) -> ListobsOutputs: ...

    @dosho.pystep(image=images.CASA6, write_paths=["outputvis"])
    def mstransform(ctx, vis: Path, outputvis: Path, ...) -> MstransformOutputs: ...

A pystep whose registered name isn't a valid Python identifier passes it
explicitly -- ``@dosho.pystep(name="fitstoolz-header", ...)`` on a
function called ``header``. Importing these trusted modules does not run
the function bodies. Dosho and Shinobi share the helpers that derive
parameter schemas from annotations and defaults.

Two lookup interfaces, one set of objects
---------------------------------------------

``from dosho.cabs import wsclean`` is the direct interface, for a caller
that knows the tool's name at write-time. Nothing is imported eagerly: a
name resolves on first access, through the same ``dosho.registry.get``
everything else takes, and repeated access returns the same object.

``dosho.get(name)`` is the parallel, string-keyed lookup for a caller
that only knows the tool's name at *runtime*.
It is keyed by registered name (``msutils-addcol``) rather than by the
attribute (``addcol``), and resolves to the exact same objects. Picking
one over the other is purely about whether the caller knows the name at
write-time or run-time. Both return neutral definitions without importing
Shinobi. ``Recipe.add_step`` adapts either form; ``shinobi.cabs.get`` and
``shinobi.cabs.adapt_definition`` expose explicit runtime objects.

Underneath both, shinobi's provider protocol prefers the document form:
it tries :func:`dosho.registry.get_document` first, which returns
``("dosho-cab-v1", text)`` without parsing or importing a schema. Shinobi's
adapter delegates document building and parameter compilation to Dosho,
then validates framework declarations before constructing a runnable ``Cab``.
:func:`dosho.registry.loader_options` supplies the explicit package roots
used by static includes and the resolved ``{KEY: ref}`` image map, so a
deployment's ``$DOSHO_IMAGES``/``$DOSHO_IMAGE_<KEY>`` overrides still decide
the reference at load time. A pystep has no
document, so ``get_document`` raises ``KeyError`` for one and the
protocol falls through to ``get``.

Finite files read through a stem or directory can be declared with
``derived_reads`` rather than pretending a stem is an input file. Each named
read declares ``member: file`` or ``directory`` and a finite ``family`` of
paths; required members are checked before cache lookup. The flag-restore
cab declares the saved version inside ``{ms}.flagversions`` this way, and
WSClean declares its selected channel model files. These declarations need
shinobi's shared derived-read support; they remain static data and never
execute tool code to discover a schema. ``nullable: false`` on defaulted
mode controls accepts omission and rejects an explicit null.

See :doc:`read_only_access` for guarded imaging variants and the access audit.

Before registering a static definition, run
``dosho validate path/to/my-cabs.yaml`` with ``dosho[validation]``
installed. This checks native defaults and declaration structure; parameters
labelled ``requires stimela-ninja to validate`` still need framework checks.
See :doc:`validation` for the supported file structure and limits.
