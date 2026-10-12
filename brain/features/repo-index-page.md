# Repository landing page

`apt-mirror --config projects.yaml index --index-out <path>` renders the HTML page
served at the root of `deb.arzaroth.com`: how to install the keyring, the APT
source (deb822 and one-line forms), and the list of mirrored projects.

- Template: `apt_mirror/templates/index.html.j2` (shipped in the wheel), or any
  Jinja file via `--index-template`. Autoescaped.
- Context: `projects` (`{name, url}` sorted case-insensitively by name, `url` =
  `https://github.com/<repo>`), `keyring_package`, `keyring_version`,
  `keyring_deb_url`, `keyring_path`.
- `keyring_deb_url` is hard-coded to
  `https://deb.arzaroth.com/pool/main/<first letter>/<package>/<package>_<version>_all.deb`,
  the path Aptly gives the keyring package once it is in the `upstream` repo; the
  apt source commands in the template hard-code `https://deb.arzaroth.com/`,
  suite `all`, component `main`. Hosting elsewhere means editing both.
- The commands detect the client arch with `dpkg --print-architecture`; copy
  buttons are inline JS. There is no build step.
- Default output is `index.html` in the working directory; it is generated, not
  committed. Regenerate after adding or removing a project.

## Sources

- `apt_mirror/repo_index.py`
- `apt_mirror/templates/index.html.j2`
- `apt_mirror/cli.py` (`index`)
- `tests/test_repo_index.py`
