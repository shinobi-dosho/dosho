"""Inert Python step declarations, with no schema or framework dependency."""

from __future__ import annotations

import inspect
import json
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from ._scientific import require_scientific_support


@dataclass(frozen=True)
class PystepDefinition:
    """Inert decorator options; the function itself remains ordinary Python."""

    _options: dict[str, Any]

    def __post_init__(self):
        object.__setattr__(self, "_options", deepcopy(self._options))

    @property
    def options(self) -> dict[str, Any]:
        """An independent copy of the options captured at decoration time."""
        return deepcopy(self._options)


def pystep(
    *,
    name=None,
    info=None,
    image=None,
    venv=None,
    backend=None,
    cache=None,
    cache_dir=None,
    sandbox=None,
    harvest=None,
    write_paths=None,
    dataset_accesses=None,
    fits_accesses=None,
    scientific_contracts=None,
    **params,
):
    """Mark a trusted function for execution without wrapping or running it.

    Signature validation happens when a schema is requested or an execution
    framework adapts the definition. Options and per-call constants are data.
    """
    options = dict(
        name=name,
        info=info,
        image=image,
        venv=venv,
        backend=backend,
        cache=cache,
        cache_dir=cache_dir,
        sandbox=sandbox,
        harvest=harvest,
        write_paths=write_paths,
        dataset_accesses=dataset_accesses,
        fits_accesses=fits_accesses,
        **params,
    )

    if scientific_contracts is not None:
        options["scientific_contracts"] = json.loads(
            json.dumps(scientific_contracts, allow_nan=False)
        )

    def decorate(func):
        if not inspect.isfunction(func):
            raise TypeError("@dosho.pystep requires a Python function")
        func.__dosho_pystep__ = PystepDefinition(options)
        return func

    return decorate


def get_pystep_definition(
    func, *, scientific_contracts_version: int | None = None
) -> PystepDefinition | None:
    """Return declaration metadata only for explicitly marked functions."""
    value = getattr(func, "__dosho_pystep__", None)
    if not inspect.isfunction(func) or not isinstance(value, PystepDefinition):
        return None
    if "scientific_contracts" in value._options:
        require_scientific_support(
            value._options["scientific_contracts"], scientific_contracts_version
        )
    return value
