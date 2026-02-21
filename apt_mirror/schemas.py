"""YAML/JSON schema definitions for configuration validation."""

# Yamale schema for YAML validation
YAMALE_SCHEMA = """
config:
  maintainer_email: str(required=False)
  docker_image: str(required=False)
  http_timeout: num(required=False)
  subprocess_timeout: int(required=False)
  default_versions: int(required=False)
  build_debian_revision: int(required=False)
  keyring_package: str(required=False)
  keyring_version: str(required=False)

projects:
  list(include('project'))

---
project:
  name: str()
  repo: str()
  type: enum('deb', 'build', required=False)
  patterns: list(str(), required=False)
  build_fallback: bool(required=False)
  build_patterns: list(str(), required=False)
  extra_files: list(include('extra_file'), required=False)

extra_file:
  source: enum('archive', 'repo', 'repo_build', 'raw')
  path: str()
  dest: str()
  mode: enum('copy', 'symlink', required=False)
  gzip: bool(required=False)
  build_command: str(required=False)
  build_workdir: str(required=False)
"""

# JSON Schema for JSON validation
JSON_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "config": {
            "type": "object",
            "properties": {
                "maintainer_email": {"type": "string"},
                "docker_image": {"type": "string"},
                "http_timeout": {"type": "number"},
                "subprocess_timeout": {"type": "integer"},
                "default_versions": {"type": "integer"},
                "build_debian_revision": {"type": "integer"},
                "keyring_package": {"type": "string"},
                "keyring_version": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "projects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "repo": {"type": "string"},
                    "type": {"enum": ["deb", "build"]},
                    "patterns": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "build_fallback": {"type": "boolean"},
                    "build_patterns": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "extra_files": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "source": {
                                    "enum": ["archive", "repo", "repo_build", "raw"]
                                },
                                "path": {"type": "string"},
                                "dest": {"type": "string"},
                                "mode": {"enum": ["copy", "symlink"]},
                                "gzip": {"type": "boolean"},
                                "build_command": {"type": "string"},
                                "build_workdir": {"type": "string"},
                            },
                            "required": ["source", "path", "dest"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["name", "repo"],
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}

__all__ = ["YAMALE_SCHEMA", "JSON_SCHEMA"]
