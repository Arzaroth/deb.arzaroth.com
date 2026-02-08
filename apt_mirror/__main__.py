"""Module entry point for `python -m apt_mirror`."""

try:
    from .cli import main
except ImportError:  # pragma: no cover - fallback for direct script execution
    from apt_mirror.cli import main

if __name__ == "__main__":
    main()
