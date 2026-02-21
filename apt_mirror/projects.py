"""Project configuration types and loading helpers with YAML/JSON validation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
import yamale
from jsonschema import validate as json_validate

from .schemas import JSON_SCHEMA, YAMALE_SCHEMA

# Create yamale schema object once
_yamale_schema = yamale.make_schema(content=YAMALE_SCHEMA)


@dataclass(slots=True, frozen=True)
class ExtraFile:
    source: str
    path: str
    dest: str
    mode: str = "copy"
    gzip: bool = False
    build_command: str | None = None
    build_workdir: str = "."


@dataclass(slots=True, frozen=True)
class Project:
    name: str
    repo: str
    type: str
    patterns: list[str] | None = None
    build_fallback: bool = False
    build_patterns: list[str] | None = None
    extra_files: list[ExtraFile] | None = None


@dataclass(slots=True, frozen=True)
class Config:
    """Global configuration from YAML config file."""

    maintainer_email: str = "deb-party <deb@arzaroth.com>"
    docker_image: str = "debian:bookworm"
    http_timeout: float = 60.0
    subprocess_timeout: int = 300
    default_versions: int = 5
    build_debian_revision: int = 1
    keyring_package: str = "arzaroth-archive-keyring"
    keyring_version: str = "1.0.0"


def _load_raw_data(cfg_path: Path) -> dict[str, Any]:
    """Load raw configuration data from JSON or YAML file with validation."""
    suffix = cfg_path.suffix.lower()
    content = cfg_path.read_text(encoding="utf-8")

    if suffix in (".yaml", ".yml"):
        # Validate YAML using Yamale
        data = yaml.safe_load(content)
        yamale.validate(
            _yamale_schema, yamale.make_data(path=str(cfg_path)), strict=True
        )
        return data
    else:
        # Validate JSON using jsonschema
        data = json.loads(content)
        json_validate(instance=data, schema=JSON_SCHEMA)
        return data


def load_config_and_projects(
    cfg_path: Path,
) -> tuple[Config, list[Project]]:
    """Load global config and projects from YAML or JSON file.

    Args:
        cfg_path: Path to configuration file (.yaml, .yml, or .json)

    Returns:
        Tuple of (Config, list[Project])

    Raises:
        ValueError: If configuration is invalid
        yamale.YamaleError: If YAML validation fails
        jsonschema.ValidationError: If JSON validation fails
    """
    data = _load_raw_data(cfg_path)

    # Load global config
    config_data = data.get("config", {})
    config = Config(
        maintainer_email=config_data.get(
            "maintainer_email", "deb-party <deb@arzaroth.com>"
        ),
        docker_image=config_data.get("docker_image", "debian:bookworm"),
        http_timeout=float(config_data.get("http_timeout", 60.0)),
        subprocess_timeout=int(config_data.get("subprocess_timeout", 300)),
        default_versions=int(config_data.get("default_versions", 5)),
        build_debian_revision=int(config_data.get("build_debian_revision", 1)),
        keyring_package=str(
            config_data.get("keyring_package", "arzaroth-archive-keyring")
        ),
        keyring_version=str(config_data.get("keyring_version", "1.0.0")),
    )

    # Load projects
    projects_data = data.get("projects", [])
    projects: list[Project] = []
    for item in projects_data:
        extra_raw = item.get("extra_files") or []
        extras: list[ExtraFile] | None = None
        if extra_raw:
            extras = [ExtraFile(**entry) for entry in extra_raw]

        projects.append(
            Project(
                name=item["name"],
                repo=item["repo"],
                type=item.get("type", "deb"),
                patterns=item.get("patterns"),
                build_fallback=bool(item.get("build_fallback", False)),
                build_patterns=item.get("build_patterns"),
                extra_files=extras,
            )
        )

    return config, projects


def load_projects_from_json(cfg_path: Path) -> list[Project]:
    """Legacy function for backward compatibility.

    Loads only projects (no config) from JSON file.
    """
    _, projects = load_config_and_projects(cfg_path)
    return projects


def select_projects(
    projects: list[Project], only: list[str] | None, skip: list[str] | None
) -> list[Project]:
    """Filter projects by include/exclude lists."""
    filtered: list[Project] = []
    names = {proj.name for proj in projects}
    if only:
        unknown = [name for name in only if name not in names]
        if unknown:
            raise KeyError(f"Unknown project(s) in --only: {', '.join(unknown)}")
    for proj in projects:
        if only and proj.name not in only:
            continue
        if skip and proj.name in skip:
            continue
        filtered.append(proj)
    return filtered


__all__ = [
    "Config",
    "ExtraFile",
    "Project",
    "load_config_and_projects",
    "load_projects_from_json",
    "select_projects",
]
