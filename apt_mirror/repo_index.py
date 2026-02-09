"""Generate repository landing page from project config."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .projects import load_config_and_projects

DEFAULT_TEMPLATE_NAME = "index.html.j2"


def default_template_path() -> Path:
    return Path(
        str(resources.files("apt_mirror") / "templates" / DEFAULT_TEMPLATE_NAME)
    )


def _project_url(repo: str) -> str:
    return f"https://github.com/{repo}"


def _keyring_deb_url(package_name: str, version: str) -> str:
    first = package_name[0].lower() if package_name else "a"
    filename = f"{package_name}_{version}_all.deb"
    return f"https://deb.arzaroth.com/pool/main/{first}/{package_name}/{filename}"


def _keyring_path(package_name: str) -> str:
    return f"/usr/share/keyrings/{package_name}.gpg"


def render_index(
    template_path: Path,
    projects: list[dict[str, str]],
    keyring_package: str,
    keyring_version: str,
) -> str:
    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=select_autoescape(("html", "xml")),
    )
    template = env.get_template(template_path.name)
    return template.render(
        projects=projects,
        keyring_package=keyring_package,
        keyring_version=keyring_version,
        keyring_deb_url=_keyring_deb_url(keyring_package, keyring_version),
        keyring_path=_keyring_path(keyring_package),
    )


def generate_index(config_path: Path, template_path: Path, output_path: Path) -> None:
    config, loaded_projects = load_config_and_projects(config_path)
    loaded_projects = sorted(loaded_projects, key=lambda project: project.name.lower())
    projects = [
        {
            "name": project.name,
            "url": _project_url(project.repo),
        }
        for project in loaded_projects
    ]
    rendered = render_index(
        template_path,
        projects,
        keyring_package=config.keyring_package,
        keyring_version=config.keyring_version,
    )
    output_path.write_text(rendered, encoding="utf-8")
