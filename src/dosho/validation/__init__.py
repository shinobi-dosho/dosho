"""Optional, framework-independent cab validation and argv formatting."""

from dosho._scientific import SCIENTIFIC_CONTRACT_VERSION

from .compiled import CabSpec, CompiledCab
from .compiler import build_document, compile_cab, describe_cab, parse_document
from .exceptions import UnsupportedFlavourError
from .modelgen import TypeBinding, build_model, dtype_to_type, sanitize, sanitize_unique
from .policies import build_argv, is_executable_flavour, require_executable_flavour
from .schema import ParamMeta, ParamPattern, ParamSegment, Policies

__all__ = [
    "FORMATTER_CONTRACT_VERSION",
    "SCHEMA_CONTRACT_VERSION",
    "SCIENTIFIC_CONTRACT_VERSION",
    "CabSpec",
    "CompiledCab",
    "ParamMeta",
    "ParamPattern",
    "ParamSegment",
    "Policies",
    "TypeBinding",
    "UnsupportedFlavourError",
    "build_argv",
    "build_document",
    "build_model",
    "compile_cab",
    "describe_cab",
    "dtype_to_type",
    "is_executable_flavour",
    "parse_document",
    "require_executable_flavour",
    "sanitize",
    "sanitize_unique",
]

SCHEMA_CONTRACT_VERSION = 1
FORMATTER_CONTRACT_VERSION = 1
