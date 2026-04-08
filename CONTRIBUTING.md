# Contributing to mxlm

Issues and PRs welcome. This document is split into two parts:

1. **The privacy checklist** — mandatory reading before you `git add` anything in your own mxlm workspace. mxlm is, by design, the most personal codebase you will ever run. Accidentally committing harvested data is a serious, unrecoverable mistake.
2. **Normal contributor guidance** — how to add features, harvesters, tests, and docs.

---

## The privacy checklist (read this first)

If you are committing to this repository — whether as the original maintainer or as a contributor working on a fork — run through this list every single time before you push.

### 1. Confirm git status only shows what you expect

```bash
git status
git ls-files --others --exclude-standard    # the exact list that will be committed
```

The following directories and files should **never** appear in that list:

- `.mxlm/` — config, harvest metadata, training data, browser auth state
- `entries/` — raw harvested entries (iMessage, Chrome, email, etc.)
- `wiki/` — the synthesized wiki built from your data
- `data/` (except `data/samples/`) — any input data you drop in
- `registry.yaml` — your real project registry (contains paths + repo URLs)
- `docs/graph/` — generated knowledge graphs (contain absolute paths)
- `src/mxlm/graphify-out/` — graphify cache (contains absolute paths)
- Anything ending in `.env`, `.pem`, `.key`, `credentials*`

The repo's `.gitignore` excludes all of these by default. **Do not use `git add -f`** on any of them, and do not edit `.gitignore` to relax these rules.

### 2. Never grep only for names

A common mistake is sweeping for personally-identifying *tokens* (your name, email, usernames, employer) and calling it done. This misses the other major class of leak: **quantitative fingerprints**.

Stats like "26 projects managed", "978 skills", "190K code nodes" can be as identifying as a name, especially when combined. If you are writing docs or screenshots, replace real operational numbers with either:

- Explicitly labeled demo numbers (e.g. `"2,733 entries (demo)"`)
- Generic language (e.g. `"scales to thousands of documents"`)

Sweep for numbers that could only have come from your real environment:

```bash
# Examples — adapt to your own situation
rg -n '\b(190|978|26|15)\b' README.md ONE-PAGER.md docs/
```

### 3. Never commit screenshots of the dashboard or wiki without redacting

`mxlm ui` shows your real articles by default. If you screenshot the dashboard for docs or marketing, switch to demo mode first:

```bash
mxlm demo    # launches UI against ~/.mxlm-demo/ with fictional data
```

The demo dataset is designed to be screenshot-safe.

### 4. Check for symlinks into personal data

If you ever create convenience symlinks like `ln -s ~/Library/Messages/chat.db ./data/chat.db`, git on some platforms will happily dereference and commit the target. Keep symlinks out of the repo entirely:

```bash
find . -maxdepth 4 -type l -not -path './.venv/*' -not -path './.git/*'
```

### 5. When in doubt, make a fresh clone and run mxlm there

The safest way to verify a commit is clean is to clone the remote into a new directory, check out your branch, and confirm that `mxlm status` reports zero entries and zero wiki articles. If it reports anything above zero, you've committed personal data.

### 6. Recovery if you already committed personal data

1. **Do not push.** If you already pushed, rotate anything secret (browser tokens, API keys) and force-push only after wiping history with `git filter-repo`.
2. Remove the file from the index and from git history:
   ```bash
   git rm --cached <path>
   git filter-repo --invert-paths --path <path>
   ```
3. Add the path to `.gitignore`.
4. Rotate any credentials that may have been exposed.
5. If the repo is public and the leak is sensitive, consider deleting the repo and creating a new one — even force-pushed history can be recovered from GitHub's caches and archived forks.

---

## Normal contributor guidance

### Adding a new harvester

Harvesters live in `src/mxlm/harvest/`. Each harvester is a single module with:

- A module-level `DESCRIPTION` constant
- A `source_exists()` function that returns `True` if the data source is accessible on this machine
- A `harvest(entries_dir, verbose, **kwargs)` function that reads the source and writes markdown entries via `write_entry()` from `harvest/base.py`

Good reference implementations:

- `chrome.py` — local SQLite read + filesystem parse
- `github_stars.py` — API access via `gh` CLI
- `x_twitter.py` — browser automation via AppleScript

Register the new harvester in `harvest/__init__.py` under `HARVESTERS`.

### Writing tests

There are no tests yet. If you add tests, put them under `tests/` at the repo root and make sure they use mock data only — never the real `.mxlm/` or `entries/` from the developer's environment.

### Docs

- `README.md` — the public-facing overview
- `ONE-PAGER.md` — denser architectural summary
- `docs/roadmap/` — the 4N1D roadmap for mxlm itself

When editing docs, remember: every number you write becomes a quantitative fingerprint. Label demo stats as demo, and use generic language for anything else.

---

## License

All contributions are accepted under the MIT license in [LICENSE](LICENSE).
