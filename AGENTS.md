# dosho -- agent notes

`dosho` is shinobi's (Stimela Ninja) cab repository. Read first:

- [`CONTRIBUTING.md`](CONTRIBUTING.md): setup, tests, lint, docs build, PR
  process, image publication, commit trailers.
- [`docs/concepts/authoring.rst`](docs/concepts/authoring.rst): cab vs.
  pystep, document format, strict MS contract rules, `ParamPattern`, product
  families, images, `cab_index.yaml`, lookup.
- [`docs/concepts/msv2_contracts.rst`](docs/concepts/msv2_contracts.rst) and
  `read_only_access.rst`: the strict MS set and its limits.
- [Organisation conventions](https://github.com/shinobi-dosho/.github/blob/main/AGENTS.md)
  and stimela-ninja's `AGENTS.md`. This file wins where they disagree.

## Core rule: cabs are data, not code

A cab document declares a schema. In any format, it must never contain:

- **Executable content**, e.g. cult-cargo's `dynamic_schema`. Never import or
  execute an external tool's schema-generation code.
- **An expression or substitution language** (`=IFSET(...)`,
  `{recipe.name}`). `implicit` is plain `str.format` over the step's own
  validated inputs, nothing more.
- **Executable composition.** `_include`/`_use` resolve only through
  caller-supplied filesystem roots, never by importing packages.

Dynamic parameter families are hand-transcribed `ParamPattern`s; dynamic
outputs are `implicit` templates or declarative `ProductFamily` rules. If a
behaviour fits neither, leave it out until a real pipeline needs it -- don't
invent a mechanism.

Binary cabs are YAML under `src/dosho/documents/`. Python-package tools (no
standalone binary) are `@dosho.pystep` functions under `src/dosho/cabs/`,
importing the tool via `ctx.import_func` inside the container at execution
time. Don't add Python-authored cabs (`define_cab`) to this repo; it is
public API for downstream users only.

`cab_index.yaml` is hand-maintained. Don't generate it.

## Dosho/Shinobi boundary

Dosho owns schemas, validation, policies, patterns and argv formatting;
Shinobi owns framework types, wiring, execution, datasets and caches. Dosho
(including `dosho.validation`, lookup, docs and catalogue generation) must
never import Shinobi.

## Repo layout

```
src/dosho/
  cab_index.yaml   # registry: name -> document or module/symbol, attr, experimental
  documents/       # one <name>.yaml per binary cab; image: is a manifest key
  cabs/            # @dosho.pystep functions per tool family; __init__ resolves
                   # every tool lazily via registry.get
  registry.py      # get()/get_document()/list_cabs(); shinobi.cabs entry point
  validation/      # schema compilation and argv formatting (dosho[validation])
  images.yaml      # image manifest; images.py exposes keys as constants
  cargo/           # Dockerfiles: shared pip/ template plus per-tool dirs
  cli.py           # dosho list/show/validate and dosho images
  _spack.py        # dosho spack: environments for running without containers
  environments.py  # reads those environments; used by frameworks
  _builder.py      # define_cab(), public API only
tests/             # test_<tool>.py per port; test_documents.py,
                   # test_registry.py, test_dataset_contracts.py
docs/_ext/cab_catalog.py  # generates docs/reference/cabs.rst
```

A new tool touches its definition, `cab_index.yaml`, `cabs/__init__.py`'s
`__all__`, a test, and the regenerated catalogue.

## Conventions

- **YAML uses `.yaml`.** Exceptions: `.github/workflows/` keeps `.yml`, and
  prose naming an upstream file keeps its spelling (cult-cargo's `cubical.yml`).
- **Images.** A PR adding or moving an image tag isn't done at green CI: say
  in the description that a maintainer must comment `/build-images` and the
  workflow must confirm publication before merge. Don't suggest merging
  before that reply, and never post the command yourself unless asked.
- **Attribution.** Commits end with `Assisted-by: <LLM> <MODEL>` (e.g.
  `Assisted-by: Claude Opus 5`), replacing any default `Co-authored-by:`
  trailer for the assistant. PR descriptions carry no trailer, badge or
  "Generated with" line.
- **Review against the tree.** Verify a claim that something "doesn't exist"
  or "is unused" against the repo, not just the diff.
- **Temporary data** goes in a git-ignored directory in the worktree (e.g.
  `.work-cache/`), with `TMPDIR` and caches pointed there. Not `/tmp` or
  `/scratch` (`/tmp` shares Docker's filesystem). Clean up afterwards.
