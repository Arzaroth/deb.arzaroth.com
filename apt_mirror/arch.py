"""Architecture helpers shared across the packaging pipeline."""

from __future__ import annotations

from .constants import ARCH_CANON, MUSL_RX


def canonical_arch(arch: str) -> str:
    return ARCH_CANON.get(arch, arch)


def arch_variants(arch: str) -> list[str]:
    variants: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        if value and value not in seen:
            variants.append(value)
            seen.add(value)

    add(arch)
    canon = canonical_arch(arch)
    add(canon)
    for raw, mapped in ARCH_CANON.items():
        if mapped == canon:
            add(raw)
    return variants


def prefer_key(name: str) -> tuple[int, str]:
    return (0 if MUSL_RX.search(name) else 1, name)


__all__ = ["canonical_arch", "arch_variants", "prefer_key"]
