import json
import os
import sys
from pathlib import Path

import pytest


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from apt_mirror.projects import (  # noqa: E402
    Project,
    load_config_and_projects,
    load_projects_from_json,
    select_projects,
)


def test_load_config_and_projects_yaml_with_extras(tmp_path: Path):
    cfg = tmp_path / "projects.yaml"
    cfg.write_text(
        """
config:
  maintainer_email: test@example.invalid
  docker_image: debian:bookworm
  http_timeout: 12.5
  subprocess_timeout: 120
  default_versions: 9
  build_debian_revision: 2

projects:
  - name: tool
    repo: owner/tool
    type: build
    build_debian_revision: 4
    build_debian_revision_for: 2.0.0
    patterns:
      - tool-.*-{arch}\\.tar\\.gz
    extra_files:
      - source: archive
        path: README.md
        dest: usr/share/doc/{package}/README.md
      - source: repo_build
        path: doc/_build/html
        dest: usr/share/doc/{package}/html
        build_command: make -C doc html
""",
        encoding="utf-8",
    )

    config, projects = load_config_and_projects(cfg)
    assert config.maintainer_email == "test@example.invalid"
    assert config.default_versions == 9
    assert config.build_debian_revision == 2
    assert config.keyring_package == "arzaroth-archive-keyring"
    assert config.keyring_version == "1.0.0"
    assert len(projects) == 1
    assert projects[0].type == "build"
    assert projects[0].build_debian_revision == 4
    assert projects[0].build_debian_revision_for == "2.0.0"
    assert projects[0].extra_files is not None
    assert projects[0].extra_files[0].source == "archive"
    assert projects[0].extra_files[1].source == "repo_build"
    assert projects[0].extra_files[1].build_command == "make -C doc html"


def test_load_config_and_projects_json_and_legacy_loader(tmp_path: Path):
    cfg = tmp_path / "projects.json"
    cfg.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "name": "tool",
                        "repo": "owner/tool",
                        "patterns": ["tool-.*-{arch}\\.deb"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    config, projects = load_config_and_projects(cfg)
    assert config.default_versions == 5
    assert config.build_debian_revision == 1
    assert config.keyring_package == "arzaroth-archive-keyring"
    assert config.keyring_version == "1.0.0"
    assert projects[0].type == "deb"

    legacy = load_projects_from_json(cfg)
    assert [proj.name for proj in legacy] == ["tool"]


def test_select_projects_filters_and_reports_unknown():
    cfg_projects = [
        Project(name="a", repo="o/a", type="deb"),
        Project(name="b", repo="o/b", type="deb"),
        Project(name="c", repo="o/c", type="deb"),
    ]

    selected = select_projects(cfg_projects, only=["a", "c"], skip=["c"])
    assert [proj.name for proj in selected] == ["a"]

    with pytest.raises(KeyError):
        select_projects(cfg_projects, only=["missing"], skip=None)


def test_load_config_and_projects_custom_keyring_fields(tmp_path: Path):
    cfg = tmp_path / "projects.yaml"
    cfg.write_text(
        """
config:
  build_debian_revision: 3
  keyring_package: custom-keyring
  keyring_version: 7.8.9

projects:
  - name: tool
    repo: owner/tool
""",
        encoding="utf-8",
    )

    config, _ = load_config_and_projects(cfg)
    assert config.build_debian_revision == 3
    assert config.keyring_package == "custom-keyring"
    assert config.keyring_version == "7.8.9"
