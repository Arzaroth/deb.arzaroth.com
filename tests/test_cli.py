import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import attr
import click
import pytest
from click.testing import CliRunner


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.cli as cli  # noqa: E402
from apt_mirror.projects import Config, Project  # noqa: E402


@dataclass(slots=True)
class FakeIssue:
    level: str
    check: str
    message: str


def _opts(
    aptly_mode: str = "cli",
    no_publish: bool = False,
    aptly_architectures: tuple[str, ...] = (),
) -> cli.CliOptions:
    return cli.CliOptions(
        archs=("amd64",),
        versions=5,
        include_prereleases=False,
        build_missing=False,
        aptly_mode=aptly_mode,
        aptly_repo="upstream",
        aptly_distribution="stable",
        aptly_endpoint="filesystem:srvdeb:.",
        aptly_api_url="http://127.0.0.1:8080",
        aptly_component="main",
        aptly_architectures=aptly_architectures,
        aptly_gpg_key=None,
        no_publish=no_publish,
        maintainer_email="deb-party <deb@arzaroth.com>",
        build_debian_revision=1,
    )


def _invocation(tmp_path: Path) -> cli.CliInvocation:
    return cli.CliInvocation(
        config_path=tmp_path / "projects.yaml",
        out_dir=tmp_path / "out",
        archs=("amd64",),
        versions=5,
        include_prereleases=False,
        build_missing=False,
        aptly_mode="none",
        aptly_repo="upstream",
        aptly_distribution="stable",
        aptly_endpoint="filesystem:srvdeb:.",
        aptly_api_url="http://127.0.0.1:8080",
        aptly_component="main",
        aptly_architectures=(),
        aptly_gpg_key=None,
        only=(),
        skip=(),
        no_publish=True,
    )


def test_normalizers_and_validate_invocation():
    assert cli._normalize_arches(()) == ["amd64"]
    assert cli._normalize_arches(("amd64", "amd64", "arm64")) == ["amd64", "arm64"]
    assert cli._normalize_publish_arches(()) == []
    assert cli._normalize_publish_arches(("amd64", "amd64")) == ["amd64"]

    cli._validate_invocation("none", "")
    with pytest.raises(click.UsageError):
        cli._validate_invocation("cli", "")


def test_load_selected_projects_wraps_keyerror(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(cli, "load_config_and_projects", lambda _: (Config(), []))

    def fake_select(projects, only, skip):
        raise KeyError("bad")

    monkeypatch.setattr(cli, "select_projects", fake_select)
    with pytest.raises(click.ClickException):
        cli._load_selected_projects(tmp_path / "cfg.yaml", ("a",), ())


def test_load_selected_projects_success_and_finalize_no_debs(
    monkeypatch, tmp_path: Path
):
    proj = Project(name="a", repo="o/a", type="deb")
    monkeypatch.setattr(cli, "load_config_and_projects", lambda _: (Config(), [proj]))
    monkeypatch.setattr(cli, "select_projects", lambda projects, only, skip: projects)

    _, selected = cli._load_selected_projects(tmp_path / "cfg.yaml", (), ())
    assert selected == [proj]

    # no packages should no-op early
    cli._finalize_cli_publish([], _opts(), ["amd64"])


def test_process_projects_handles_success_errors_and_api(monkeypatch, tmp_path: Path):
    projects = [
        Project(name="ok", repo="o/ok", type="deb"),
        Project(name="sub", repo="o/sub", type="deb"),
        Project(name="err", repo="o/err", type="deb"),
        Project(name="none", repo="o/none", type="deb"),
    ]
    outputs = {
        "ok": tmp_path / "ok.deb",
        "sub": subprocess.CalledProcessError(1, ["x"]),
        "err": RuntimeError("boom"),
        "none": None,
    }
    prints = []
    uploads = []

    def fake_process_project(
        proj,
        arch,
        out_dir,
        versions,
        include_prereleases,
        build_missing,
        maintainer,
        build_debian_revision,
    ):
        out = outputs[proj.name]
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(cli, "process_project", fake_process_project)
    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))
    monkeypatch.setattr(
        cli, "aptly_api_upload", lambda api, up, deb: uploads.append(("upload", deb))
    )
    monkeypatch.setattr(
        cli, "aptly_api_import", lambda api, repo, up: uploads.append(("import", repo))
    )

    result = cli._process_projects(projects, _opts(aptly_mode="api"), tmp_path, "amd64")

    assert result == [tmp_path / "ok.deb"]
    assert uploads == [("upload", tmp_path / "ok.deb"), ("import", "upstream")]
    assert any("subprocess failed" in str(line) for line in prints)
    assert any("error: boom" in str(line) for line in prints)


def test_process_projects_api_error_is_reported(monkeypatch, tmp_path: Path):
    project = Project(name="ok", repo="o/ok", type="deb")
    prints = []

    monkeypatch.setattr(
        cli,
        "process_project",
        lambda *args, **kwargs: tmp_path / "ok.deb",
    )
    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))
    monkeypatch.setattr(
        cli,
        "aptly_api_upload",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("api fail")),
    )

    result = cli._process_projects(
        [project], _opts(aptly_mode="api"), tmp_path, "amd64"
    )
    assert result == [tmp_path / "ok.deb"]
    assert any("aptly API error" in str(line) for line in prints)


def test_finalize_cli_publish_paths(monkeypatch, tmp_path: Path):
    calls = []
    opts = _opts()

    monkeypatch.setattr(
        cli,
        "aptly_repo_add_cli",
        lambda repo, debs: calls.append(("add", repo, list(debs))),
    )
    monkeypatch.setattr(cli, "make_snapshot_name", lambda repo: "snap")
    monkeypatch.setattr(
        cli,
        "aptly_snapshot_create_cli",
        lambda repo, snap: calls.append(("snap", repo, snap)),
    )
    monkeypatch.setattr(cli, "aptly_publish_exists_cli", lambda endpoint, dist: False)
    monkeypatch.setattr(
        cli,
        "aptly_publish_snapshot_cli",
        lambda *args: calls.append(("publish_snapshot", args)),
    )
    monkeypatch.setattr(
        cli,
        "aptly_publish_switch_cli",
        lambda *args: calls.append(("publish_switch", args)),
    )

    deb = tmp_path / "a.deb"
    cli._finalize_cli_publish([deb, deb], opts, ["amd64"])
    assert any(item[0] == "publish_snapshot" for item in calls)

    monkeypatch.setattr(cli, "aptly_publish_exists_cli", lambda endpoint, dist: True)
    calls.clear()
    cli._finalize_cli_publish([deb], opts, ["amd64"])
    assert any(item[0] == "publish_switch" for item in calls)

    def fail_repo(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["aptly"])

    monkeypatch.setattr(cli, "aptly_repo_add_cli", fail_repo)
    with pytest.raises(click.ClickException, match="aptly repo add failed"):
        cli._finalize_cli_publish([deb], opts, ["amd64"])


def test_finalize_cli_publish_other_failures(monkeypatch, tmp_path: Path):
    deb = tmp_path / "a.deb"
    opts = _opts(aptly_architectures=("amd64",))

    monkeypatch.setattr(cli, "aptly_repo_add_cli", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "make_snapshot_name", lambda repo: "snap")

    def fail_snapshot(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["aptly"])

    monkeypatch.setattr(cli, "aptly_snapshot_create_cli", fail_snapshot)
    with pytest.raises(click.ClickException, match="snapshot create failed"):
        cli._finalize_cli_publish([deb], opts, ["amd64"])

    monkeypatch.setattr(cli, "aptly_snapshot_create_cli", lambda *args, **kwargs: None)

    def fail_list(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["aptly"])

    monkeypatch.setattr(cli, "aptly_publish_exists_cli", fail_list)
    with pytest.raises(click.ClickException, match="publish list failed"):
        cli._finalize_cli_publish([deb], opts, ["amd64"])

    monkeypatch.setattr(cli, "aptly_publish_exists_cli", lambda *args, **kwargs: True)

    def fail_publish(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["aptly"])

    monkeypatch.setattr(cli, "aptly_publish_switch_cli", fail_publish)
    with pytest.raises(click.ClickException, match="aptly publish failed"):
        cli._finalize_cli_publish([deb], opts, ["amd64"])


def test_publish_new_debs_cli_and_api(monkeypatch):
    prints = []
    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))

    called = []
    monkeypatch.setattr(
        cli, "_finalize_cli_publish", lambda new, opts, archs: called.append("finalize")
    )
    monkeypatch.setattr(
        cli, "_recover_cli_publish", lambda opts: called.append("recover")
    )

    opts_cli = _opts(aptly_mode="cli")
    cli._publish_new_debs([], opts_cli, ["amd64"])
    assert any("No new packages" in str(line) for line in prints)
    assert called == ["recover"]

    called.clear()

    cli._publish_new_debs([Path("x.deb")], opts_cli, ["amd64"])
    assert called == ["finalize"]

    called.clear()
    monkeypatch.setattr(
        cli, "aptly_api_publish_update", lambda *args: called.append("api")
    )
    cli._publish_new_debs([Path("x.deb")], _opts(aptly_mode="api"), ["amd64"])
    assert called == ["api"]


def test_recover_cli_publish_switches_when_latest_is_newer(monkeypatch):
    prints = []
    calls = []
    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))
    monkeypatch.setattr(
        cli, "aptly_latest_snapshot_for_repo", lambda repo: "upstream-2"
    )
    monkeypatch.setattr(
        cli,
        "aptly_publish_current_snapshot_cli",
        lambda endpoint, dist, component: "upstream-1",
    )
    monkeypatch.setattr(
        cli,
        "aptly_publish_switch_cli",
        lambda *args: calls.append(args),
    )

    cli._recover_cli_publish(_opts())
    assert calls
    assert any("switched publication" in str(line) for line in prints)


def test_recover_cli_publish_handles_errors(monkeypatch):
    monkeypatch.setattr(
        cli,
        "aptly_latest_snapshot_for_repo",
        lambda repo: (_ for _ in ()).throw(subprocess.CalledProcessError(1, ["aptly"])),
    )
    with pytest.raises(click.ClickException, match="unable to inspect aptly publish state"):
        cli._recover_cli_publish(_opts())


def test_recover_cli_publish_noop_and_switch_failure(monkeypatch):
    prints = []
    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))
    monkeypatch.setattr(cli, "aptly_latest_snapshot_for_repo", lambda repo: "same-snap")
    monkeypatch.setattr(
        cli,
        "aptly_publish_current_snapshot_cli",
        lambda endpoint, dist, component: "same-snap",
    )
    monkeypatch.setattr(
        cli,
        "aptly_publish_switch_cli",
        lambda *args: (_ for _ in ()).throw(
            subprocess.CalledProcessError(1, ["aptly"])
        ),
    )

    cli._recover_cli_publish(_opts())
    assert not any("unable to switch stale publication" in str(line) for line in prints)

    monkeypatch.setattr(cli, "aptly_latest_snapshot_for_repo", lambda repo: "new-snap")
    with pytest.raises(click.ClickException, match="unable to switch stale publication"):
        cli._recover_cli_publish(_opts())


def test_publish_new_debs_no_publish_and_api_error(monkeypatch):
    prints = []
    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))

    cli._publish_new_debs([Path("x.deb")], _opts(no_publish=True), ["amd64"])

    monkeypatch.setattr(
        cli,
        "aptly_api_publish_update",
        lambda *args: (_ for _ in ()).throw(RuntimeError("api publish error")),
    )
    cli._publish_new_debs([Path("x.deb")], _opts(aptly_mode="api"), ["amd64"])
    assert any("aptly API publish failed" in str(line) for line in prints)


def test_execute_cli_success_and_empty_selection(monkeypatch, tmp_path: Path):
    prints = []
    lock_events = []
    inv = _invocation(tmp_path)

    class FakeLock:
        def close(self):
            lock_events.append("closed")

    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))
    monkeypatch.setattr(
        cli,
        "_load_selected_projects",
        lambda config_path, only, skip: (
            Config(),
            [Project(name="x", repo="o/x", type="deb")],
        ),
    )
    monkeypatch.setattr(cli, "acquire_lock", lambda path: FakeLock())
    monkeypatch.setattr(
        cli, "_run_arches", lambda projects, options, out_dir: [tmp_path / "x.deb"]
    )
    monkeypatch.setattr(cli, "_publish_new_debs", lambda new_debs, options, archs: None)

    cli._execute_cli(inv)
    assert any("Done" in str(line) for line in prints)
    assert lock_events == ["closed"]

    monkeypatch.setattr(cli, "_load_selected_projects", lambda *args: (Config(), []))
    with pytest.raises(click.ClickException):
        cli._execute_cli(inv)


def test_mirror_exits_nonzero_on_partial_aptly_import(monkeypatch, tmp_path: Path):
    cfg = tmp_path / "projects.yaml"
    cfg.write_text("projects: [{name: restic, repo: restic/restic, type: build}]\n")
    monkeypatch.setattr(cli, "_run_arches", lambda *_: [tmp_path / "restic.deb"])

    def fail_add(*args):
        raise subprocess.CalledProcessError(1, ["aptly", "repo", "add"])

    monkeypatch.setattr(cli, "aptly_repo_add_cli", fail_add)
    result = CliRunner().invoke(
        cli.cli, ["--config", str(cfg), "mirror", "--out", str(tmp_path), "--aptly-mode", "cli"]
    )
    assert result.exit_code == 1
    assert "aptly repo add failed" in result.output
    assert "Done." not in result.output
    assert cli._lock_handle is None


def test_execute_cli_index_mode_generates_page(monkeypatch, tmp_path: Path):
    prints = []
    called = []
    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))
    monkeypatch.setattr(
        cli,
        "generate_index",
        lambda config, template, out: called.append((config, template, out)),
    )

    cfg = tmp_path / "projects.yaml"
    cfg.write_text("config: {}\nprojects: []\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli.cli,
        [
            "--config",
            str(cfg),
            "index",
            "--index-template",
            str(tmp_path / "repo-index.template.html"),
            "--index-out",
            str(tmp_path / "repo-index.html"),
        ],
    )
    assert result.exit_code == 0

    assert called == [
        (
            cfg,
            tmp_path / "repo-index.template.html",
            tmp_path / "repo-index.html",
        )
    ]
    assert any("Generated index" in str(line) for line in prints)


def test_run_arches_and_build_cli_options_and_signal_handler(
    monkeypatch, tmp_path: Path
):
    calls = []
    inv = _invocation(tmp_path)
    options = cli._build_cli_options(inv, ["amd64"], ["amd64"])
    assert options.aptly_mode == "none"

    monkeypatch.setattr(
        cli,
        "_process_projects",
        lambda projects, opts, out_dir, arch: [Path(f"{arch}.deb")],
    )
    result = cli._run_arches(
        [Project(name="x", repo="o/x", type="deb")], options, tmp_path
    )
    assert result == [Path("amd64.deb")]

    class FakeLock:
        def close(self):
            calls.append("closed")

    monkeypatch.setattr(cli, "_lock_handle", FakeLock())
    with pytest.raises(SystemExit):
        cli._signal_handler(2, None)
    assert calls == ["closed"]


def test_click_callback_builds_invocation(monkeypatch, tmp_path: Path):
    captured = []

    monkeypatch.setattr(cli, "_execute_cli", lambda inv: captured.append(inv))

    cfg = tmp_path / "projects.yaml"
    cfg.write_text("config: {}\nprojects: []\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli.cli,
        [
            "--config",
            str(cfg),
            "mirror",
            "--out",
            str(tmp_path / "out"),
            "--aptly-mode",
            "none",
            "--no-publish",
        ],
    )
    assert result.exit_code == 0

    assert len(captured) == 1


def test_keyring_command_builds_package(monkeypatch, tmp_path: Path):
    prints = []
    called = []
    cfg = tmp_path / "projects.yaml"
    cfg.write_text("config: {}\nprojects: []\n", encoding="utf-8")
    key = tmp_path / "repo.asc"
    key.write_text("fake", encoding="utf-8")

    monkeypatch.setattr(cli.console, "print", lambda msg: prints.append(msg))
    monkeypatch.setattr(cli, "load_config_and_projects", lambda _: (Config(), []))
    monkeypatch.setattr(
        cli,
        "build_keyring_deb",
        lambda **kwargs: called.append(kwargs)
        or (tmp_path / "arzaroth-archive-keyring_1.0.0_all.deb"),
    )

    runner = CliRunner()
    result = runner.invoke(
        cli.cli,
        [
            "--config",
            str(cfg),
            "keyring",
            "--key-file",
            str(key),
        ],
    )
    assert result.exit_code == 0
    assert called
    assert called[0]["version"] == "1.0.0"
    assert called[0]["package_name"] == "arzaroth-archive-keyring"
    assert any("Built keyring package" in str(line) for line in prints)


def test_keyring_command_uses_config_values(monkeypatch, tmp_path: Path):
    called = []
    cfg = tmp_path / "projects.yaml"
    cfg.write_text("config: {}\nprojects: []\n", encoding="utf-8")
    key = tmp_path / "repo.asc"
    key.write_text("fake", encoding="utf-8")
    config = Config(
        maintainer_email="repo@example.invalid",
        keyring_package="custom-keyring",
        keyring_version="2.3.4",
    )

    monkeypatch.setattr(cli, "load_config_and_projects", lambda _: (config, []))
    monkeypatch.setattr(
        cli,
        "build_keyring_deb",
        lambda **kwargs: called.append(kwargs)
        or (tmp_path / "custom-keyring_2.3.4_all.deb"),
    )

    runner = CliRunner()
    result = runner.invoke(
        cli.cli,
        [
            "--config",
            str(cfg),
            "keyring",
            "--key-file",
            str(key),
        ],
    )

    assert result.exit_code == 0
    assert called
    assert called[0]["version"] == "2.3.4"
    assert called[0]["package_name"] == "custom-keyring"
    assert called[0]["maintainer"] == "repo@example.invalid"


def test_doctor_command_reports_ok(monkeypatch, tmp_path: Path):
    cfg = tmp_path / "projects.yaml"
    cfg.write_text("config: {}\nprojects: []\n", encoding="utf-8")
    monkeypatch.setattr(
        cli,
        "run_checks",
        lambda **kwargs: [
            FakeIssue(level="ok", check="gpg-key", message="fingerprint ABC")
        ],
    )

    runner = CliRunner()
    result = runner.invoke(
        cli.cli,
        ["--config", str(cfg), "doctor", "--aptly-config", str(cfg)],
    )
    assert result.exit_code == 0
    assert "gpg-key" in result.output


def test_doctor_command_notify_and_fail(monkeypatch, tmp_path: Path):
    cfg = tmp_path / "projects.yaml"
    cfg.write_text("config: {}\nprojects: []\n", encoding="utf-8")
    calls = []

    monkeypatch.setattr(
        cli,
        "run_checks",
        lambda **kwargs: [FakeIssue(level="error", check="x", message="bad")],
    )

    def fake_subprocess_run(cmd, check, input, text):
        calls.append((cmd, input))

        class Res:
            returncode = 0

        return Res()

    monkeypatch.setattr(cli.subprocess, "run", fake_subprocess_run)

    runner = CliRunner()
    result = runner.invoke(
        cli.cli,
        [
            "--config",
            str(cfg),
            "doctor",
            "--aptly-config",
            str(cfg),
            "--notify-cmd",
            "cat",
        ],
    )
    assert result.exit_code != 0
    assert calls
    assert "[error]" in calls[0][1]


def test_load_config_applies_runtime_settings(monkeypatch, tmp_path: Path):
    from apt_mirror import constants

    for name in ("HTTP_TIMEOUT", "SUBPROCESS_TIMEOUT", "DOCKER_IMAGE"):
        monkeypatch.setattr(constants, name, getattr(constants, name))
    cfg = tmp_path / "projects.yaml"
    cfg.write_text(
        "config:\n"
        "  docker_image: debian:trixie\n"
        "  http_timeout: 12.5\n"
        "  subprocess_timeout: 120\n"
        "projects: []\n",
        encoding="utf-8",
    )

    cli._load_config(cfg)

    assert constants.HTTP_TIMEOUT == 12.5
    assert constants.SUBPROCESS_TIMEOUT == 120
    assert constants.DOCKER_IMAGE == "debian:trixie"


@pytest.mark.parametrize(("flag", "expected"), [(None, 9), (2, 2)])
def test_execute_cli_versions_falls_back_to_config(
    monkeypatch, tmp_path: Path, flag: int | None, expected: int
):
    seen: list[int] = []

    class FakeLock:
        def close(self):
            pass

    monkeypatch.setattr(cli.console, "print", lambda msg: None)
    monkeypatch.setattr(
        cli,
        "_load_selected_projects",
        lambda config_path, only, skip: (
            Config(default_versions=9),
            [Project(name="x", repo="o/x", type="deb")],
        ),
    )
    monkeypatch.setattr(cli, "acquire_lock", lambda path: FakeLock())

    def fake_run_arches(projects, options, out_dir):
        seen.append(options.versions)
        return []

    monkeypatch.setattr(cli, "_run_arches", fake_run_arches)
    monkeypatch.setattr(cli, "_publish_new_debs", lambda new_debs, options, archs: None)

    cli._execute_cli(attr.evolve(_invocation(tmp_path), versions=flag))

    assert seen == [expected]
