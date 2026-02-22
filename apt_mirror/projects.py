"""Project configuration types and loading helpers with Pydantic validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class ExtraFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Literal["archive", "repo", "repo_build", "raw"]
    path: str
    dest: str
    mode: Literal["copy", "symlink"] = "copy"
    gzip: bool = False
    build_command: str | None = None
    build_workdir: str = "."

    @model_validator(mode="after")
    def _validate_repo_build(self) -> "ExtraFile":
        if self.source == "repo_build" and not self.build_command:
            raise ValueError("extra_files source 'repo_build' requires build_command")
        return self


class Project(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    repo: str
    type: Literal["deb", "build"] = "deb"
    patterns: list[str] | None = None
    build_debian_revision: int | None = None
    build_debian_revision_for: str | None = None
    build_fallback: bool = False
    build_patterns: list[str] | None = None
    extra_files: list[ExtraFile] | None = None


class Config(BaseModel):
    """Global configuration from YAML/JSON config file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    maintainer_email: str = "deb-party <deb@arzaroth.com>"
    docker_image: str = "debian:bookworm"
    http_timeout: float = 60.0
    subprocess_timeout: int = 300
    default_versions: int = 5
    build_debian_revision: int = 1
    keyring_package: str = "arzaroth-archive-keyring"
    keyring_version: str = "1.0.0"


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    config: Config = Field(default_factory=Config)
    projects: list[Project] = Field(default_factory=list)


def _load_raw_data(cfg_path: Path) -> dict[str, Any]:
    suffix = cfg_path.suffix.lower()
    content = cfg_path.read_text(encoding="utf-8")

    if suffix in (".yaml", ".yml"):
        data = yaml.safe_load(content)
    else:
        data = json.loads(content)

    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Configuration root must be a mapping/object")
    return data


def load_config_and_projects(
    cfg_path: Path,
) -> tuple[Config, list[Project]]:
    """Load global config and projects from YAML or JSON file."""
    data = _load_raw_data(cfg_path)
    try:
        parsed = ProjectConfig.model_validate(data)
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc

    return parsed.config, parsed.projects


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
