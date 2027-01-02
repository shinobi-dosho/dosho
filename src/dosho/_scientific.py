"""Capability required to execute a cab with portable scientific requirements."""

SCIENTIFIC_CONTRACT_VERSION = 1


def require_scientific_support(contracts, version: int | None) -> None:
    """Refuse to hand a scientific contract to an adapter that would discard it."""
    if not isinstance(contracts, list) or any(not isinstance(item, dict) for item in contracts):
        raise ValueError("scientific_contracts must be a list of declarations")
    if contracts and (type(version) is not int or version != SCIENTIFIC_CONTRACT_VERSION):
        raise ValueError("scientific_contracts requires an executor supporting version 1")
