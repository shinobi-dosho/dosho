# dosho -- agent notes

`dosho` is shinobi's (Stimela Ninja) cab repository. Read first:

- [`CONTRIBUTING.md`](CONTRIBUTING.md): setup, tests, lint, docs build, PR
  process, image publication, commit trailers.
- [`docs/concepts/authoring.rst`](docs/concepts/authoring.rst): cab vs.
  pystep, document format, strict MS contract rules, `ParamPattern`, product
  families, images, `cab_index.yaml`, lookup.
- [`docs/concepts/msv2_contracts.rst`](docs/concepts/msv2_contracts.rst) and
  `read_only_access.rst`: the strict MS set and its limits.
- [Stimela Ninja agent guidance](https://github.com/shinobi-dosho/stimela-ninja/blob/main/AGENTS.md)
  for shared cab-boundary conventions.

Read the [organisation-wide agent conventions](https://github.com/shinobi-dosho/.github/blob/main/AGENTS.md)
before starting work. It covers worktree isolation, cross-repository references,
context management, verification and attribution. Explicit repository-specific
rules here take precedence.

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

## Finding code and tests

Use `src/dosho/cab_index.yaml` to find the registered tool definitions and
`src/dosho/images.yaml` for image definitions.

A new tool touches its definition, `cab_index.yaml`, `cabs/__init__.py`'s
`__all__`, a test, and the regenerated catalogue.

## Conventions

- **YAML uses `.yaml`.** Exceptions: `.github/workflows/` keeps `.yml`, and
  prose naming an upstream file keeps its spelling (cult-cargo's `cubical.yml`).
- **Images.** A PR adding or moving an image tag isn't done at green CI: say
  in the description that a maintainer must comment `/build-images` and the
  workflow must confirm publication before merge. Don't suggest merging
  before that reply, and never post the command yourself unless asked.
- **Temporary data** goes in a git-ignored directory in the worktree (e.g.
  `.work-cache/`), with `TMPDIR` and caches pointed there. Not `/tmp` or
  `/scratch` (`/tmp` shares Docker's filesystem). Clean up afterwards.
