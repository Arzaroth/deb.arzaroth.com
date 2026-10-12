# Architecture

The modules and the external systems they drive. Start with
[overview.md](overview.md) for the big picture, then jump to the layer you need.
Back to the root map: [../BRAIN.md](../BRAIN.md).

| File | What's here | Grep keywords |
|---|---|---|
| [overview.md](overview.md) | Data flow from `projects.yaml` to a published repo, module map, layout rules | cli, run loop, stderr prefixes, pool |
| [config.md](config.md) | `projects.yaml` schema, Pydantic models, placeholders, the config keys that are parsed but unused | Config, Project, ExtraFile, extra=forbid, {arch}, {package} |
| [github.md](github.md) | Release lookup, `GITHUB_TOKEN`, the 401 fallback, retry, atomic download | latest_release, http_json, http_download, tenacity, .part |
| [pipeline.md](pipeline.md) | Per-project decision: local versions, freshness, asset choice, download, pruning, lock | process_project, have_latest, VER_RX, choose_asset, prefer_key, prune, flock |
| [packaging.md](packaging.md) | Repackaging an upstream archive or binary into a `.deb` with `dpkg-deb` in Docker | build_deb_from_release, find_primary_binary, docker_dpkg_build, repo_build |
| [aptly.md](aptly.md) | `cli` / `api` / `none` modes, snapshot naming, publish vs switch, stale-publish recovery, signing | aptly repo add, snapshot, publish switch, -gpg-key, aptly api |
| [testing.md](testing.md) | The monkeypatched suite, the opt-in Aptly container test, manual build-mode checks | pytest, monkeypatch, RUN_APTLY_INTEGRATION |

## How to use this folder

- Each file stands alone and ends with `## Sources`, the code paths to read next.
- The rules a change can break live in the repo's `AGENTS.md`; these docs describe
  the mechanism.
- What a user or operator can do with the tool lives in
  [../features/](../features/index.md); host setup lives in
  [../runbooks/](../runbooks/index.md).
