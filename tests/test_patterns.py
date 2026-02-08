import os
import sys
from typing import List

import pytest

ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from apt_mirror.arch import arch_variants  # noqa: E402
from apt_mirror.patterns import compile_patterns  # noqa: E402


def test_arch_variants_contains_aliases():
    variants = arch_variants("x86_64")
    assert "x86_64" in variants
    assert "amd64" in variants
    assert variants[0] == "x86_64"


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_compile_patterns_substitutes_arch(arch: str):
    patterns: List[str] = [
        "package-{arch}-unknown-linux-musl\\.tar\\.gz",
        "package-{arch}\\.deb",
    ]
    compiled = compile_patterns(patterns, arch)
    assert compiled, "compiled patterns should not be empty"
    canonical_variants = set(arch_variants(arch))
    for regex in compiled:
        assert any(variant in regex.pattern for variant in canonical_variants)


def test_compile_patterns_deduplicates_results():
    patterns: List[str] = ["pkg-{arch}", "pkg-{arch}"]
    compiled = compile_patterns(patterns, "amd64")
    unique_patterns = {regex.pattern for regex in compiled}
    assert len(unique_patterns) == len(set(arch_variants("amd64")))


def test_compile_patterns_raises_on_unknown_placeholder():
    with pytest.raises(ValueError):
        compile_patterns(["pkg-{missing}"], "amd64")
