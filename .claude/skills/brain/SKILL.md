---
name: brain
description: Use and maintain the brain/ knowledge base - the committed docs describing how DEB Party works (architecture, features, runbooks, decisions, glossary) - together with AGENTS.md, which holds the rules a change can break. Invoke when the user asks how or where something works ("how does pruning work", "when does a build project rebuild", "how is the snapshot published"), when onboarding, or when asked to update, audit or fix the brain after a change. Read brain/BRAIN.md first; navigate via the indexes, not a whole-tree grep.
---

# The brain

`brain/` is the committed knowledge base: how DEB Party works, written so you
can answer without reading the source. Use it as the first stop for
understanding, and keep it true to the code. `AGENTS.md` is its companion: the
rules a change can break.

## Navigating (to answer a question)

1. Open `brain/BRAIN.md` - the entry index. It has topic tables and a **Find by
   question** table.
2. Drill via the sub-indexes: `brain/architecture/index.md` (the how),
   `brain/features/index.md` (the what) and `brain/runbooks/index.md` (the host
   procedures). Don't grep the whole tree; the indexes are the routing layer.
3. Land on the leaf doc. It is self-contained and ends with a `## Sources` list
   of the real code paths - follow those only if the doc isn't enough or you
   suspect drift.
4. Terms -> `brain/glossary.md` (each with the synonyms to avoid). Rationale /
   "why not the other way" -> `brain/decisions.md`.
5. About to change code -> also read `AGENTS.md`.

Structure:

```
brain/BRAIN.md                 root index + find-by-question
brain/stack.md  operations.md  glossary.md  decisions.md
brain/architecture/index.md    overview config github pipeline packaging
                               aptly testing
brain/features/index.md        mirror-run deb-mirroring build-mode extra-files
                               revisions repo-index-page keyring-package doctor
brain/runbooks/index.md        first-time-setup aptly http-server
```

## Maintaining (after a change)

The brain is load-bearing and the rule is in `AGENTS.md` ("The brain
(knowledge base)"). The code is the source of truth - if a doc disagrees with
reality, fix the doc.

- A change that makes a brain doc wrong fixes that doc **in the same branch**,
  as its own docs layer on top of the behaviour commit (one kind of work per
  commit, each leaving the tree green).
- New feature (a subcommand, a flag, a project `type`, a `projects.yaml` key)
  -> add or extend `brain/features/<name>.md`, then a row in
  `brain/features/index.md` and the features table in `brain/BRAIN.md` (and a
  Find-by-question row if it answers a new question). A config key also goes in
  `brain/architecture/config.md`.
- Moved subsystem (release lookup, freshness, pruning, packaging, Aptly modes)
  -> the matching `brain/architecture/*.md` and its index rows.
- Changed host procedure (systemd units, credentials, web server, manual Aptly
  commands) -> the matching `brain/runbooks/*.md`.
- New non-obvious decision -> `brain/decisions.md`: the decision, the why and
  the rejected alternatives. One with real alternatives gets the next
  `### NNNN` number; a smaller one is a bullet.
- New or renamed term -> `brain/glossary.md`: bold term, one definition, a link
  to its doc, and an `Avoid:` list of synonyms.
- New rule a future change could break -> a line in `AGENTS.md` stating the rule
  and the reason, naming the test that asserts it; the brain doc links there
  rather than repeating it.
- Stack or dependency change -> `brain/stack.md`; gate, CI or release change ->
  `brain/operations.md`.
- User-visible flag, subcommand or config key -> also `README.md`.
- Style: dense, skimmable, present tense, normal prose. No em-dashes.
  Cross-link siblings with relative markdown links. Cite source paths and test
  names instead of restating code. End each leaf with `## Sources`.

What does **not** go in: anything git history already records, per-project
notes about individual entries in `projects.yaml` (the file and its comments
hold those), and real hostnames, tokens or key IDs beyond the ones the runbooks
already use.

## Auditing (drift check on request)

When asked to verify the brain matches reality:

1. Scope it to the relevant leaf doc(s) - don't re-audit everything.
2. For each, read the `## Sources` paths and confirm the doc's claims still
   hold: function and test names (`git grep`), constants and their values
   (`apt_mirror/constants.py`), config keys (`apt_mirror/projects.py`), CLI
   flags (`uv run apt-mirror <command> --help`), aptly invocations
   (`apt_mirror/aptly.py`), the gate (`.github/workflows/ci.yml`).
3. Where they diverge, the code wins: correct the doc. Note what you changed.
4. If a subsystem moved or a feature shipped or was removed, update the indexes
   (`BRAIN.md`, the three `index.md`) too so navigation stays accurate.
5. Check links: every relative link resolves, and no doc points at a path that
   no longer exists.

For a broad audit, fan out read-only agents (one per architecture, feature or
runbook doc) that each diff their doc against its `## Sources` and return
`{doc, claim, reality, fix}`, then apply the fixes yourself. A personal
`docs-update` skill, where installed, can do the scoping; this skill is the map
it should follow here.
