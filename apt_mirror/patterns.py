"""Pattern compilation helpers for asset selection."""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable

from .arch import arch_variants


@functools.lru_cache(maxsize=128)
def _compile_patterns_cached(
    patterns: tuple[str, ...], arch: str
) -> list[re.Pattern[str]]:
    """Cached version of pattern compilation."""
    compiled: list[re.Pattern[str]] = []
    seen: set[str] = set()
    variants = arch_variants(arch)
    for pattern in patterns:
        for variant in variants:
            try:
                formatted = pattern.format(arch=variant)
            except KeyError as exc:
                raise ValueError(
                    f"Pattern '{pattern}' missing placeholder: {exc}"
                ) from exc
            if formatted in seen:
                continue
            compiled.append(re.compile(formatted))
            seen.add(formatted)
    return compiled


def compile_patterns(patterns: Iterable[str], arch: str) -> list[re.Pattern[str]]:
    """Compile patterns for the given architecture (cached)."""
    return _compile_patterns_cached(tuple(patterns), arch)


__all__ = ["compile_patterns"]
