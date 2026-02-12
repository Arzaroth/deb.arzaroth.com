import json
import os
import shutil
import subprocess
import sys
import textwrap
import unittest
import uuid
from pathlib import Path

import pytest


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _build_deb(out_dir: Path, payload_text: str, build_image: str) -> Path:
    pkg_root = out_dir / "pkg"
    control_dir = pkg_root / "DEBIAN"
    control_dir.mkdir(parents=True)
    (control_dir / "control").write_text(
        "\n".join(
            [
                "Package: foo",
                "Version: 1.0.0",
                "Section: utils",
                "Priority: optional",
                "Architecture: amd64",
                "Maintainer: deb-party <deb@arzaroth.com>",
                "Description: integration package",
                "",
            ]
        ),
        encoding="utf-8",
    )
    payload = pkg_root / "usr/share/doc/foo/payload.txt"
    payload.parent.mkdir(parents=True)
    payload.write_text(payload_text, encoding="utf-8")

    out_deb = out_dir / "foo_1.0.0_amd64.deb"
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-e",
            "HOME=/tmp",
            "-v",
            f"{out_dir}:/work",
            build_image,
            "dpkg-deb",
            "--build",
            "/work/pkg",
            "/work/foo_1.0.0_amd64.deb",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return out_deb


def _ensure_aptly_image(image: str, context_dir: Path) -> None:
    inspect = subprocess.run(
        ["docker", "image", "inspect", image],
        check=False,
        capture_output=True,
        text=True,
    )
    if inspect.returncode == 0:
        return

    context_dir.mkdir(parents=True, exist_ok=True)
    dockerfile = context_dir / "Dockerfile"
    dockerfile.write_text(
        textwrap.dedent(
            """
            FROM debian:bookworm
            RUN apt-get update \
                && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates curl gnupg \
                && install -d /etc/apt/keyrings \
                && curl -fsSL https://www.aptly.info/pubkey.txt \
                   | gpg --dearmor -o /etc/apt/keyrings/aptly.gpg \
                && echo 'deb [signed-by=/etc/apt/keyrings/aptly.gpg] http://repo.aptly.info/ squeeze main' \
                   > /etc/apt/sources.list.d/aptly.list \
                && apt-get update \
                && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends aptly \
                && rm -rf /var/lib/apt/lists/*
            ENTRYPOINT ["aptly"]
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )

    build = subprocess.run(
        ["docker", "build", "-t", image, str(context_dir)],
        check=False,
        capture_output=True,
        text=True,
    )
    if build.returncode != 0:
        raise unittest.SkipTest(
            f"unable to build Aptly test image {image}: {build.stderr.strip()}"
        )


@pytest.mark.skipif(
    os.getenv("RUN_APTLY_INTEGRATION") != "1",
    reason="set RUN_APTLY_INTEGRATION=1 to run Aptly container integration tests",
)
def test_aptly_container_add_snapshot_switch_and_conflicts(tmp_path: Path):
    if shutil.which("docker") is None:
        raise unittest.SkipTest("docker is not available")

    image = os.getenv("APTLY_TEST_IMAGE", "deb-party/aptly-test:bookworm")
    build_image = os.getenv("DEB_BUILD_IMAGE", "debian:bookworm")
    _ensure_aptly_image(image, tmp_path / "aptly-image")
    pulled_build = subprocess.run(
        ["docker", "pull", build_image],
        check=False,
        capture_output=True,
        text=True,
    )
    if pulled_build.returncode != 0:
        raise unittest.SkipTest(
            f"unable to pull .deb build image {build_image}: {pulled_build.stderr.strip()}"
        )

    work_dir = tmp_path / "work"
    work_dir.mkdir()

    vol_suffix = uuid.uuid4().hex[:8]
    root_volume = f"aptly-root-{vol_suffix}"
    publish_volume = f"aptly-publish-{vol_suffix}"
    subprocess.run(["docker", "volume", "create", root_volume], check=True)
    subprocess.run(["docker", "volume", "create", publish_volume], check=True)

    deb1 = _build_deb(work_dir / "v1", "payload-v1", build_image)
    deb1_target = work_dir / "foo_1.0.0_amd64.deb"
    deb1_target.write_bytes(deb1.read_bytes())
    deb2 = _build_deb(work_dir / "v2", "payload-v2", build_image)
    deb2_target = work_dir / "foo_1.0.0_amd64_v2.deb"
    deb2_target.write_bytes(deb2.read_bytes())

    cfg_path = tmp_path / "aptly.conf"
    cfg_path.write_text(
        json.dumps(
            {
                "rootDir": "/var/lib/aptly",
                "gpgDisableSign": True,
                "FileSystemPublishEndpoints": {
                    "pub": {
                        "rootDir": "/publish",
                        "linkMethod": "copy",
                        "verifyMethod": "md5",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    run_cmd = [
        "docker",
        "run",
        "-d",
        "--rm",
        "-v",
        f"{root_volume}:/var/lib/aptly",
        "-v",
        f"{publish_volume}:/publish",
        "-v",
        f"{work_dir}:/work",
        "-v",
        f"{cfg_path}:/tmp/.aptly.conf:ro",
        "--entrypoint",
        "sh",
        image,
        "-c",
        "trap : TERM INT; sleep infinity & wait",
    ]
    container_id = subprocess.run(
        run_cmd, check=True, capture_output=True, text=True
    ).stdout.strip()

    def exec_aptly(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "docker",
                "exec",
                container_id,
                "aptly",
                "-config=/tmp/.aptly.conf",
                *args,
            ],
            check=check,
            capture_output=True,
            text=True,
        )

    try:
        exec_aptly("repo", "create", "-distribution=all", "-component=main", "upstream")
        exec_aptly("repo", "add", "upstream", "/work/foo_1.0.0_amd64.deb")
        exec_aptly("snapshot", "create", "snap-1", "from", "repo", "upstream")
        exec_aptly(
            "publish",
            "snapshot",
            "-distribution=all",
            "-component=main",
            "snap-1",
            "filesystem:pub:.",
        )

        replace_fail = exec_aptly(
            "repo",
            "add",
            "upstream",
            "/work/foo_1.0.0_amd64_v2.deb",
            check=False,
        )
        assert replace_fail.returncode != 0
        replace_output = (replace_fail.stdout + replace_fail.stderr).lower()
        assert (
            "already exists and is different" in replace_output
            or "conflict in package" in replace_output
        )

        exec_aptly(
            "repo",
            "add",
            "-force-replace",
            "upstream",
            "/work/foo_1.0.0_amd64_v2.deb",
        )
        exec_aptly("snapshot", "create", "snap-2", "from", "repo", "upstream")

        switch_fail = exec_aptly(
            "publish",
            "switch",
            "all",
            "filesystem:pub:.",
            "snap-2",
            check=False,
        )
        if switch_fail.returncode != 0:
            switch_output = (switch_fail.stdout + switch_fail.stderr).lower()
            assert (
                "file already exists and is different" in switch_output
                or "already exists" in switch_output
                or "conflict" in switch_output
            )

            exec_aptly(
                "publish",
                "switch",
                "-force-overwrite",
                "all",
                "filesystem:pub:.",
                "snap-2",
            )

        listed = exec_aptly("publish", "list")
        assert "snap-2" in listed.stdout
    finally:
        subprocess.run(
            ["docker", "rm", "-f", container_id],
            check=False,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["docker", "volume", "rm", "-f", root_volume],
            check=False,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["docker", "volume", "rm", "-f", publish_volume],
            check=False,
            capture_output=True,
            text=True,
        )
