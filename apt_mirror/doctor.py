"""Repository health checks for signing and published metadata."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import constants


@dataclass(slots=True, frozen=True)
class DoctorIssue:
    level: str
    check: str
    message: str


@dataclass(slots=True, frozen=True)
class KeyStatus:
    key_id: str
    fingerprint: str | None
    expires_at: datetime | None


def _parse_endpoint_root(aptly_cfg: dict, endpoint: str) -> Path:
    if not endpoint.startswith("filesystem:"):
        raise ValueError(f"Unsupported endpoint format: {endpoint}")
    _, name, prefix = endpoint.split(":", 2)
    endpoints = aptly_cfg.get("FileSystemPublishEndpoints") or {}
    endpoint_cfg = endpoints.get(name)
    if not isinstance(endpoint_cfg, dict):
        raise ValueError(f"Unknown filesystem endpoint in aptly config: {name}")
    root = endpoint_cfg.get("rootDir")
    if not isinstance(root, str) or not root:
        raise ValueError(f"Missing rootDir for endpoint: {name}")
    if prefix in {"", "."}:
        return Path(root)
    return Path(root) / prefix


def _load_aptly_config(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_key_status(key_id: str) -> KeyStatus:
    result = subprocess.run(
        ["gpg", "--batch", "--with-colons", "--list-keys", key_id],
        check=True,
        capture_output=True,
        text=True,
        timeout=constants.SUBPROCESS_TIMEOUT,
    )
    fingerprint: str | None = None
    expires_at: datetime | None = None
    for line in result.stdout.splitlines():
        parts = line.split(":")
        if not parts:
            continue
        rec_type = parts[0]
        if rec_type == "fpr" and len(parts) > 9 and parts[9]:
            fingerprint = parts[9]
            continue
        if rec_type == "pub" and len(parts) > 6 and parts[6]:
            expires_at = datetime.fromtimestamp(int(parts[6]), UTC)
    return KeyStatus(key_id=key_id, fingerprint=fingerprint, expires_at=expires_at)


def _verify_inrelease(inrelease: Path, keyring: Path) -> tuple[bool, str | None, str]:
    result = subprocess.run(
        ["gpgv", "--keyring", str(keyring), str(inrelease)],
        check=False,
        capture_output=True,
        text=True,
        timeout=constants.SUBPROCESS_TIMEOUT,
    )
    output = (result.stderr or "") + (result.stdout or "")
    match = re.search(r"using [A-Za-z0-9 ]*key ([0-9A-F]{16,40})", output)
    signer = match.group(1) if match else None
    return result.returncode == 0, signer, output.strip()


def run_checks(
    *,
    aptly_config_path: Path,
    aptly_endpoint: str,
    distribution: str,
    expected_keyring: Path,
    warn_days: int,
) -> list[DoctorIssue]:
    issues: list[DoctorIssue] = []
    try:
        aptly_cfg = _load_aptly_config(aptly_config_path)
    except Exception as exc:
        return [DoctorIssue("error", "aptly-config", f"unable to read config: {exc}")]

    key_id = aptly_cfg.get("gpgKey")
    if not isinstance(key_id, str) or not key_id:
        issues.append(
            DoctorIssue("error", "gpg-key", "gpgKey is missing in aptly config")
        )
        return issues

    try:
        status = _read_key_status(key_id)
    except Exception as exc:
        issues.append(
            DoctorIssue("error", "gpg-key", f"unable to inspect key {key_id}: {exc}")
        )
        return issues

    if status.fingerprint:
        issues.append(
            DoctorIssue(
                "ok",
                "gpg-key",
                f"fingerprint {status.fingerprint} (key {status.key_id})",
            )
        )

    now = datetime.now(UTC)
    if status.expires_at is None:
        issues.append(DoctorIssue("ok", "gpg-expiry", "key does not expire"))
    else:
        remaining_days = (status.expires_at - now).days
        if remaining_days < 0:
            issues.append(
                DoctorIssue(
                    "error",
                    "gpg-expiry",
                    f"key expired on {status.expires_at.date().isoformat()}",
                )
            )
        elif remaining_days <= warn_days:
            issues.append(
                DoctorIssue(
                    "warn",
                    "gpg-expiry",
                    f"key expires in {remaining_days} day(s) on {status.expires_at.date().isoformat()}",
                )
            )
        else:
            issues.append(
                DoctorIssue(
                    "ok",
                    "gpg-expiry",
                    f"key valid for {remaining_days} day(s), until {status.expires_at.date().isoformat()}",
                )
            )

    try:
        publish_root = _parse_endpoint_root(aptly_cfg, aptly_endpoint)
    except Exception as exc:
        issues.append(DoctorIssue("error", "publish-endpoint", str(exc)))
        return issues

    inrelease = publish_root / "dists" / distribution / "InRelease"
    if not inrelease.exists():
        issues.append(
            DoctorIssue(
                "error",
                "published-metadata",
                f"missing InRelease: {inrelease}",
            )
        )
        return issues
    issues.append(DoctorIssue("ok", "published-metadata", f"found {inrelease}"))

    if not expected_keyring.exists():
        issues.append(
            DoctorIssue(
                "warn",
                "keyring",
                f"expected keyring not found: {expected_keyring}",
            )
        )
        return issues

    ok, signer, verify_output = _verify_inrelease(inrelease, expected_keyring)
    if not ok:
        issues.append(
            DoctorIssue(
                "error",
                "inrelease-signature",
                f"verification failed: {verify_output}",
            )
        )
        return issues

    if signer:
        issues.append(DoctorIssue("ok", "inrelease-signature", f"signed by {signer}"))
        if signer.upper() != key_id.upper() and not signer.upper().endswith(
            key_id.upper()
        ):
            issues.append(
                DoctorIssue(
                    "error",
                    "signing-key-match",
                    f"InRelease signer {signer} does not match aptly gpgKey {key_id}",
                )
            )
        else:
            issues.append(
                DoctorIssue("ok", "signing-key-match", "signer matches aptly gpgKey")
            )
    else:
        issues.append(
            DoctorIssue(
                "warn",
                "inrelease-signature",
                "verified signature but could not parse signer key id",
            )
        )

    return issues


def summarize(issues: list[DoctorIssue]) -> str:
    return "\n".join(
        f"[{issue.level}] {issue.check}: {issue.message}" for issue in issues
    )


def exit_code_for(issues: list[DoctorIssue]) -> int:
    return 1 if any(issue.level == "error" for issue in issues) else 0


__all__ = [
    "DoctorIssue",
    "exit_code_for",
    "run_checks",
    "summarize",
]
