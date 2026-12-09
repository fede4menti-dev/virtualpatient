"""Sentinels for values or decisions that do not exist yet (SPEC rule 1 and rule 6).

``UNSOURCED_PLACEHOLDER`` marks a number we need but cannot source. ``PendingDecision`` marks a
policy choice the product owner has not made. Both:

* raise the moment anything tries to use them as a value;
* are found by ``vp_tools.check_placeholders`` which fails CI and writes docs/PLACEHOLDERS.md.
"""

from dataclasses import dataclass
from typing import NoReturn


class PlaceholderUsedError(RuntimeError):
    """A placeholder reached code that needed a real value."""


@dataclass(frozen=True)
class UnsourcedPlaceholder:
    """A value we need but could not source. Never usable as a number."""

    name: str
    reason: str

    def _fail(self, *_: object) -> NoReturn:
        raise PlaceholderUsedError(
            f"UNSOURCED_PLACEHOLDER '{self.name}' was used as a value ({self.reason}). "
            "Add a verified Evidence KB record instead."
        )

    __float__ = __int__ = __index__ = __bool__ = _fail
    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = _fail
    __truediv__ = __rtruediv__ = __pow__ = __rpow__ = __lt__ = __le__ = __gt__ = __ge__ = _fail


def UNSOURCED_PLACEHOLDER(name: str, reason: str) -> UnsourcedPlaceholder:  # noqa: N802
    """Create a named placeholder. Every call site is listed by the CI placeholder gate."""
    return UnsourcedPlaceholder(name=name, reason=reason)


@dataclass(frozen=True)
class PendingDecision:
    """A policy decision still open in docs/OPEN_QUESTIONS.md. Raises when consulted."""

    question_id: str
    summary: str

    def require(self) -> NoReturn:
        raise PlaceholderUsedError(
            f"Pending decision {self.question_id} ('{self.summary}') must be made before this "
            "code path can run. See docs/OPEN_QUESTIONS.md."
        )
