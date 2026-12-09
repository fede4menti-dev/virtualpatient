"""Canonical JSON for hashing (DES-041).

Rules: UTF-8, object keys sorted, no insignificant whitespace, floats in Python's shortest
round-trip form, NaN/Infinity rejected, only JSON types allowed (no silent str() of objects).
"""

import hashlib
import math
import json
from typing import Any


class CanonicalisationError(ValueError):
    """Value cannot be represented canonically."""


def _check(value: Any, path: str) -> None:  # noqa: ANN401
    if value is None or isinstance(value, bool | int | str):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonicalisationError(f"non-finite float at {path}")
        return
    if isinstance(value, list | tuple):
        for i, v in enumerate(value):
            _check(v, f"{path}[{i}]")
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise CanonicalisationError(f"non-string key {k!r} at {path}")
            _check(v, f"{path}.{k}")
        return
    raise CanonicalisationError(f"unsupported type {type(value).__name__} at {path}")


def canonical_json(value: Any) -> str:  # noqa: ANN401
    _check(value, "$")
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def canonical_hash(value: Any) -> str:  # noqa: ANN401
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
