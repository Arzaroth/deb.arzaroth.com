"""Command-line interface for the apt mirror tool."""

from __future__ import annotations

import signal
import subprocess
import sys
import shlex
from collections.abc import Iterable
import json
from pathlib import Path
from typing import Any

import attr
import click
from rich.console import Console

from .aptly import (
    aptly_api_import,
    aptly_api_publish_update,
    aptly_api_upload,
    aptly_latest_snapshot_for_repo,
    aptly_publish_current_snapshot_cli,
    aptly_publish_exists_cli,
    aptly_publish_snapshot_cli,
    aptly_publish_switch_cli,
    aptly_repo_add_cli,
    aptly_snapshot_create_cli,
    make_snapshot_name,
)
from .arch import canonical_arch
from .constants import (
    DEFAULT_APTLY_API_URL,
    DEFAULT_APTLY_DISTRIBUTION,
    DEFAULT_APTLY_ENDPOINT,
    DEFAULT_APTLY_REPO,
    LOCKFILE_NAME,
)
from .keyring import build_keyring_deb
from .repo_index import default_template_path, generate_index
from .locking import LockHandle, acquire_lock
from .doctor import exit_code_for, run_checks, summarize
from .pipeline import process_project
from . import constants
from .projects import Config, Project, load_config_and_projects, select_projects

console = Console()

CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"]}

# Global lock handle for signal handlers
_lock_handle: LockHandle | None = None


@attr.frozen
class CliOptions:
    archs: tuple[str, ...]
    versions: int
    include_prereleases: bool
    build_missing: bool
    aptly_mode: str
    aptly_repo: str
    aptly_distribution: str
    aptly_endpoint: str
    aptly_api_url: str
    aptly_component: str
    aptly_architectures: tuple[str, ...]
    aptly_gpg_key: str | None
    no_publish: bool
    maintainer_email: str
    build_debian_revision: int


@attr.frozen
class CliInvocation:
    config_path: Path
    out_dir: Path
    archs: tuple[str, ...]
    versions: int | None
    include_prereleases: bool
    build_missing: bool
    aptly_mode: str
    aptly_repo: str
    aptly_distribution: str
    aptly_endpoint: str
    aptly_api_url: str
    aptly_component: str
    aptly_architectures: tuple[str, ...]
    aptly_gpg_key: str | None
    only: tuple[str, ...]
    skip: tuple[str, ...]
    no_publish: bool


def _signal_handler(signum, frame) -> None:  # noqa: ARG001
    """Global signal handler that cleans up lock and exits."""
    global _lock_handle
    if _lock_handle is not None:
        try:
            _lock_handle.close()
        finally:
            sys.exit(1)


# Set up signal handlers once at module load time
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, _signal_handler)


def _process_projects(
    projects: Iterable[Project],
    opts: CliOptions,
    out_dir: Path,
    arch: str,
) -> list[Path]:
    new_paths: list[Path] = []
    for proj in projects:
        console.print(f"[bold blue]→[/bold blue] {proj.name} [dim][{arch}][/dim]")
        try:
            deb_path = process_project(
                proj,
                arch,
                out_dir,
                opts.versions,
                opts.include_prereleases,
                opts.build_missing,
                maintainer=opts.maintainer_email,
                build_debian_revision=opts.build_debian_revision,
            )
        except subprocess.CalledProcessError as exc:
            console.print(f"  [red]✗[/red] subprocess failed ({exc.cmd}): {exc}")
            continue
        except Exception as exc:
            console.print(f"  [red]✗[/red] error: {exc}")
            continue

        if not deb_path:
            continue

        new_paths.append(deb_path)

        if opts.aptly_mode == "api":
            try:
                upload_dir = opts.aptly_repo
                aptly_api_upload(opts.aptly_api_url, upload_dir, deb_path)
                aptly_api_import(opts.aptly_api_url, opts.aptly_repo, upload_dir)
            except Exception as exc:
                console.print(f"  [red]✗[/red] aptly API error: {exc}")
                continue

    return new_paths


def _finalize_cli_publish(
    new_debs: list[Path],
    opts: CliOptions,
    archs: list[str],
) -> None:
    unique_debs = list(dict.fromkeys(new_debs))
    if not unique_debs:
        return

    try:
        aptly_repo_add_cli(opts.aptly_repo, unique_debs)
    except subprocess.CalledProcessError as exc:
        console.print(f"[red]✗[/red] aptly repo add failed: {exc}")
        return

    snapshot = make_snapshot_name(opts.aptly_repo)
    try:
        aptly_snapshot_create_cli(opts.aptly_repo, snapshot)
    except subprocess.CalledProcessError as exc:
        console.print(f"[red]✗[/red] aptly snapshot create failed: {exc}")
        return

    architectures = (
        list(opts.aptly_architectures)
        if opts.aptly_architectures
        else list({canonical_arch(arch) for arch in archs})
    )

    try:
        published = aptly_publish_exists_cli(
            opts.aptly_endpoint, opts.aptly_distribution
        )
    except subprocess.CalledProcessError as exc:
        console.print(f"[red]✗[/red] aptly publish list failed: {exc}")
        return

    try:
        if not published:
            aptly_publish_snapshot_cli(
                snapshot,
                opts.aptly_endpoint,
                opts.aptly_distribution,
                opts.aptly_component,
                architectures,
                opts.aptly_gpg_key,
            )
        else:
            aptly_publish_switch_cli(
                snapshot,
                opts.aptly_endpoint,
                opts.aptly_distribution,
                opts.aptly_component,
                architectures,
                opts.aptly_gpg_key,
            )
    except subprocess.CalledProcessError as exc:
        console.print(f"[red]✗[/red] aptly publish failed: {exc}")


def _normalize_arches(archs: tuple[str, ...]) -> list[str]:
    values = archs or ("amd64",)
    return list(dict.fromkeys(values))


def _normalize_publish_arches(aptly_architectures: tuple[str, ...]) -> list[str]:
    if not aptly_architectures:
        return []
    return list(dict.fromkeys(aptly_architectures))


def _load_config(config_path: Path) -> tuple[Config, list[Project]]:
    config, projects = load_config_and_projects(config_path)
    constants.HTTP_TIMEOUT = config.http_timeout
    constants.SUBPROCESS_TIMEOUT = config.subprocess_timeout
    constants.DOCKER_IMAGE = config.docker_image
    return config, projects


def _load_selected_projects(
    config_path: Path, only: tuple[str, ...], skip: tuple[str, ...]
) -> tuple[Config, list[Project]]:
    config, projects = _load_config(config_path)
    try:
        selected = select_projects(projects, list(only) or None, list(skip) or None)
        return config, selected
    except KeyError as exc:
        raise click.ClickException(str(exc)) from exc


def _build_cli_options(
    invocation: CliInvocation,
    arch_list: list[str],
    publish_arch_list: list[str],
) -> CliOptions:
    return CliOptions(
        archs=tuple(arch_list),
        versions=Config().default_versions,
        include_prereleases=invocation.include_prereleases,
        build_missing=invocation.build_missing,
        aptly_mode=invocation.aptly_mode.lower(),
        aptly_repo=invocation.aptly_repo,
        aptly_distribution=invocation.aptly_distribution,
        aptly_endpoint=invocation.aptly_endpoint,
        aptly_api_url=invocation.aptly_api_url,
        aptly_component=invocation.aptly_component,
        aptly_architectures=tuple(publish_arch_list),
        aptly_gpg_key=invocation.aptly_gpg_key,
        no_publish=invocation.no_publish,
        maintainer_email="deb-party <deb@arzaroth.com>",
        build_debian_revision=1,
    )


def _validate_invocation(aptly_mode: str, repo: str) -> None:
    if aptly_mode in {"cli", "api"} and not repo:
        raise click.UsageError("--aptly-mode cli/api requires --aptly-repo")


def _run_arches(
    projects: Iterable[Project],
    options: CliOptions,
    out_dir: Path,
) -> list[Path]:
    all_new_debs: list[Path] = []
    for arch in options.archs:
        new_paths = _process_projects(projects, options, out_dir, arch)
        if new_paths:
            all_new_debs.extend(new_paths)
    return all_new_debs


def _publish_new_debs(
    new_debs: list[Path],
    options: CliOptions,
    arch_list: list[str],
) -> None:
    if options.no_publish:
        return

    mode = options.aptly_mode
    if mode == "cli":
        if new_debs:
            _finalize_cli_publish(new_debs, options, arch_list)
        else:
            _recover_cli_publish(options)
            console.print("[yellow]No new packages; skipping snapshot.[/yellow]")
        return

    if mode == "api" and new_debs:
        try:
            aptly_api_publish_update(
                options.aptly_api_url,
                options.aptly_endpoint,
                options.aptly_distribution,
                options.aptly_repo,
            )
        except Exception as exc:
            console.print(f"[red]✗[/red] aptly API publish failed: {exc}")


def _recover_cli_publish(options: CliOptions) -> None:
    try:
        latest_snapshot = aptly_latest_snapshot_for_repo(options.aptly_repo)
        current_snapshot = aptly_publish_current_snapshot_cli(
            options.aptly_endpoint,
            options.aptly_distribution,
            options.aptly_component,
        )
    except subprocess.CalledProcessError as exc:
        console.print(
            f"[yellow]![/yellow] unable to inspect aptly publish state: {exc}"
        )
        return

    if (
        not latest_snapshot
        or not current_snapshot
        or latest_snapshot == current_snapshot
    ):
        return

    try:
        aptly_publish_switch_cli(
            latest_snapshot,
            options.aptly_endpoint,
            options.aptly_distribution,
            options.aptly_component,
            list(options.aptly_architectures),
            options.aptly_gpg_key,
        )
        console.print(
            "[green]↻[/green] switched publication to latest snapshot "
            f"[bold]{latest_snapshot}[/bold]"
        )
    except subprocess.CalledProcessError as exc:
        console.print(f"[yellow]![/yellow] unable to switch stale publication: {exc}")


def _execute_cli(invocation: CliInvocation) -> None:
    global _lock_handle

    arch_list = _normalize_arches(invocation.archs)
    publish_arch_list = _normalize_publish_arches(invocation.aptly_architectures)
    options = _build_cli_options(invocation, arch_list, publish_arch_list)

    _validate_invocation(options.aptly_mode, options.aptly_repo)

    config, selected = _load_selected_projects(
        invocation.config_path, invocation.only, invocation.skip
    )
    options = attr.evolve(
        options,
        maintainer_email=config.maintainer_email,
        build_debian_revision=config.build_debian_revision,
        versions=(
            invocation.versions
            if invocation.versions is not None
            else config.default_versions
        ),
    )
    if not selected:
        raise click.ClickException("No projects to process after filters")

    invocation.out_dir.mkdir(parents=True, exist_ok=True)
    _lock_handle = acquire_lock(invocation.out_dir / LOCKFILE_NAME)

    try:
        new_debs = _run_arches(selected, options, invocation.out_dir)
        _publish_new_debs(new_debs, options, arch_list)
        console.print("[bold green]✓ Done.[/bold green]")
    finally:
        if _lock_handle is not None:
            _lock_handle.close()
            _lock_handle = None


@click.group(context_settings=CONTEXT_SETTINGS)
@click.option(
    "--config",
    "config_path",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
    default=Path("projects.yaml"),
    show_default=True,
    help="Path to projects configuration file (YAML or JSON)",
)
@click.pass_context
def cli(ctx: click.Context, config_path: Path) -> None:
    """Run mirror or index workflows."""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config_path


@cli.command("mirror")
@click.option(
    "--out",
    "out_dir",
    type=click.Path(path_type=Path, file_okay=False),
    required=True,
    help="Output pool directory",
)
@click.option(
    "--arch",
    "archs",
    multiple=True,
    default=("amd64",),
    show_default=True,
    help="Target architecture(s) to mirror; repeatable",
)
@click.option(
    "--versions",
    default=None,
    type=int,
    help="How many versions to keep per project [default: config default_versions]",
)
@click.option(
    "--include-prereleases",
    is_flag=True,
    help="Include GitHub prereleases when resolving the latest release",
)
@click.option(
    "--build-missing",
    is_flag=True,
    help="For type=build projects, repackage the upstream binary when missing locally",
)
@click.option(
    "--aptly-mode",
    type=click.Choice(["cli", "api", "none"], case_sensitive=False),
    default="cli",
    show_default=True,
    help="How to integrate with Aptly",
)
@click.option(
    "--aptly-repo",
    default=DEFAULT_APTLY_REPO,
    show_default=True,
    help="Aptly repository name (required for cli/api modes)",
)
@click.option(
    "--aptly-distribution",
    default=DEFAULT_APTLY_DISTRIBUTION,
    show_default=True,
    help="Distribution codename for publish/update",
)
@click.option(
    "--aptly-endpoint",
    default=DEFAULT_APTLY_ENDPOINT,
    show_default=True,
    help="Publish endpoint (e.g. filesystem:srvdeb:.)",
)
@click.option(
    "--aptly-component",
    default="main",
    show_default=True,
    help="Component name used when publishing",
)
@click.option(
    "--aptly-architectures",
    multiple=True,
    help="Architectures to declare when publishing (repeatable)",
)
@click.option(
    "--aptly-gpg-key",
    default=None,
    help="GPG key ID used when signing published snapshots",
)
@click.option(
    "--aptly-api-url",
    default=DEFAULT_APTLY_API_URL,
    show_default=True,
    help="Aptly API base URL when --aptly-mode=api",
)
@click.option(
    "--only",
    multiple=True,
    help="Limit processing to these project names (repeat per project)",
)
@click.option(
    "--skip",
    multiple=True,
    help="Skip processing for these project names (repeat per project)",
)
@click.option(
    "--no-publish",
    is_flag=True,
    help="Skip adding to Aptly and publishing (api mode still uploads and imports)",
)
@click.pass_context
def mirror(
    ctx: click.Context,
    **raw_args: Any,
) -> None:
    """Run the package mirror workflow."""

    invocation = CliInvocation(config_path=ctx.obj["config_path"], **raw_args)
    _execute_cli(invocation)


@cli.command("index")
@click.option(
    "--index-template",
    type=click.Path(path_type=Path, dir_okay=False),
    default=default_template_path,
    show_default=True,
    help="Path to Jinja template used for index generation",
)
@click.option(
    "--index-out",
    type=click.Path(path_type=Path, dir_okay=False),
    default=Path("index.html"),
    show_default=True,
    help="Output HTML path",
)
@click.pass_context
def index(
    ctx: click.Context,
    index_template: Path,
    index_out: Path,
) -> None:
    """Generate repository index HTML from project configuration."""

    generate_index(ctx.obj["config_path"], index_template, index_out)
    console.print(f"[bold green]✓ Generated index:[/bold green] {index_out}")


@cli.command("keyring")
@click.option(
    "--key-file",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
    required=True,
    help="Path to ASCII-armored (.asc) or binary (.gpg) public key",
)
@click.option(
    "--out-dir",
    type=click.Path(path_type=Path, file_okay=False),
    default=Path("."),
    show_default=True,
    help="Output directory for generated .deb",
)
@click.option(
    "--description",
    default="Archive keyring for Arzaroth DEB repository",
    show_default=True,
    help="Package description",
)
@click.pass_context
def keyring(
    ctx: click.Context,
    key_file: Path,
    out_dir: Path,
    description: str,
) -> None:
    """Build a distributable keyring .deb package."""

    config, _ = _load_config(ctx.obj["config_path"])
    built = build_keyring_deb(
        key_file=key_file,
        out_dir=out_dir,
        version=config.keyring_version,
        package_name=config.keyring_package,
        maintainer=config.maintainer_email,
        description=description,
    )
    console.print(f"[bold green]✓ Built keyring package:[/bold green] {built}")


@cli.command("doctor")
@click.option(
    "--aptly-config",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
    default=Path("~/.aptly.conf").expanduser(),
    show_default=True,
    help="Path to aptly configuration JSON",
)
@click.option(
    "--aptly-endpoint",
    default=DEFAULT_APTLY_ENDPOINT,
    show_default=True,
    help="Filesystem endpoint to inspect (e.g. filesystem:local:.)",
)
@click.option(
    "--distribution",
    default=DEFAULT_APTLY_DISTRIBUTION,
    show_default=True,
    help="Distribution under dists/ to verify",
)
@click.option(
    "--warn-days",
    type=int,
    default=30,
    show_default=True,
    help="Warn when signing key expires within this number of days",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit machine-readable JSON report",
)
@click.option(
    "--notify-cmd",
    default=None,
    help="Command to run when warnings/errors exist; report is sent to stdin",
)
@click.pass_context
def doctor(
    ctx: click.Context,
    aptly_config: Path,
    aptly_endpoint: str,
    distribution: str,
    warn_days: int,
    as_json: bool,
    notify_cmd: str | None,
) -> None:
    """Run health checks for Aptly publish/signing state."""

    config, _ = _load_config(ctx.obj["config_path"])
    keyring_path = Path(f"/usr/share/keyrings/{config.keyring_package}.gpg")
    issues = run_checks(
        aptly_config_path=aptly_config,
        aptly_endpoint=aptly_endpoint,
        distribution=distribution,
        expected_keyring=keyring_path,
        warn_days=warn_days,
    )

    report = summarize(issues)
    if as_json:
        payload = [
            {"level": issue.level, "check": issue.check, "message": issue.message}
            for issue in issues
        ]
        console.print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for issue in issues:
            color = {
                "ok": "green",
                "warn": "yellow",
                "error": "red",
            }.get(issue.level, "white")
            console.print(
                f"[{color}]{issue.level}[/{color}] {issue.check}: {issue.message}"
            )

    if notify_cmd and any(issue.level in {"warn", "error"} for issue in issues):
        notify_result = subprocess.run(
            shlex.split(notify_cmd),
            check=False,
            input=report,
            text=True,
        )
        if notify_result.returncode != 0:
            console.print(
                f"[yellow]![/yellow] notify command failed with exit code {notify_result.returncode}"
            )

    code = exit_code_for(issues)
    if code != 0:
        raise click.ClickException("doctor checks failed")


main = cli

__all__ = ["cli", "main"]
