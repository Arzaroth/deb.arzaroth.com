"""Retry utilities using tenacity."""

from __future__ import annotations

import urllib.error
from typing import TypeVar

from tenacity import (
    retry as tenacity_retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_fixed,
)

F = TypeVar("F")

# Default retry configuration: 3 attempts with 10s delay
default_retry = tenacity_retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(10.0),
    retry=retry_if_exception_type(
        (
            urllib.error.URLError,
            urllib.error.HTTPError,
            TimeoutError,
            OSError,
        )
    ),
    reraise=True,
)

__all__ = ["default_retry"]
