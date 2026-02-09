from pathlib import Path

from apt_mirror.repo_index import default_template_path, generate_index, render_index


def test_render_index_with_jinja_loop(tmp_path: Path):
    template = tmp_path / "repo-index.html.j2"
    template.write_text(
        (
            '<ul>{% for project in projects %}<li><a href="{{ project.url }}">'
            "{{ project.name }}</a></li>{% endfor %}</ul>"
            "<p>{{ keyring_deb_url }}</p><p>{{ keyring_path }}</p>"
        ),
        encoding="utf-8",
    )
    html = render_index(
        template,
        [
            {"name": "bat", "url": "https://github.com/sharkdp/bat"},
            {"name": "fd", "url": "https://github.com/sharkdp/fd"},
        ],
        keyring_package="arzaroth-archive-keyring",
        keyring_version="1.2.3",
    )
    assert '<a href="https://github.com/sharkdp/bat">bat</a>' in html
    assert '<a href="https://github.com/sharkdp/fd">fd</a>' in html
    assert "arzaroth-archive-keyring_1.2.3_all.deb" in html
    assert "/usr/share/keyrings/arzaroth-archive-keyring.gpg" in html


def test_default_template_path_exists():
    assert default_template_path().exists()


def test_generate_index_from_files(tmp_path: Path):
    config = tmp_path / "projects.yaml"
    config.write_text(
        """
config:
  keyring_package: custom-repo-keyring
  keyring_version: 9.9.9
projects:
  - name: zoxide
    repo: ajeetdsouza/zoxide
    type: deb
  - name: bat
    repo: sharkdp/bat
    type: deb
""".strip()
        + "\n",
        encoding="utf-8",
    )
    template = tmp_path / "repo-index.template.html"
    template.write_text(
        (
            '<ul>{% for project in projects %}<li><a href="{{ project.url }}">'
            "{{ project.name }}</a></li>{% endfor %}</ul>"
            "<p>{{ keyring_deb_url }}</p><p>{{ keyring_path }}</p>\n"
        ),
        encoding="utf-8",
    )
    out = tmp_path / "repo-index.html"

    generate_index(config, template, out)

    rendered = out.read_text(encoding="utf-8")
    assert "https://github.com/sharkdp/bat" in rendered
    assert rendered.index("bat") < rendered.index("zoxide")
    assert "custom-repo-keyring_9.9.9_all.deb" in rendered
    assert "/usr/share/keyrings/custom-repo-keyring.gpg" in rendered
