---
name: pr-docs-sync
description: >-
  Inspect a branch or pull request diff and directly update project
  documentation (docs/, CHANGELOG.md, README.md, AGENTS.md, and mkdocs.yml)
  when behavior, public APIs, layout tokens, schemas, or user-visible features
  changed. Enforces MkDocs strict build checks, Mermaid diagram rules, and
  Keep-a-Changelog [Unreleased] conventions. Use before merging a PR to keep
  docs and changelog aligned with code changes.
---

# PR Documentation & Changelog Sync

Inspect the changes on the current branch (or a specified PR) and **directly
update** every documentation file and `CHANGELOG.md` entry that is outdated or
missing important information. Keep documentation accurate, concise, and true
to how this repository is documented — do not add fluff for internal-only
implementation details.

> **Edit directly, do not commit/push automatically:** Apply the documentation
> and changelog updates in the working tree, verify the MkDocs build and docs
> tests, and report what was updated vs skipped. Only commit or push if the user
> explicitly asks.

## Step 1: Inspect the Branch or PR Diff

```bash
git log --oneline main..HEAD
git diff --name-only main...HEAD
git diff main...HEAD -- src/ pyproject.toml
```

(If given a PR number/URL, you can also inspect `gh pr view <PR> --json title,body,files`.)

Classify every change in the diff into:
- **Documented behavior / contract change:** public function signatures or
  return/error contracts, DB schema/migrations, layout tokens, routes/screens,
  keyboard shortcuts, settings, CSV rules, SRS/learning rules, or TTS behavior.
- **User-visible feature, change, or notable fix:** affects what an end user
  sees or experiences (candidate for `CHANGELOG.md` under `## [Unreleased]`).
- **Internal-only change:** private refactor, test-only change, or internal
  defensive fix that does not alter any documented behavior or user experience
  (skip docs edits).

## Step 2: Map Changed Code to Existing Documentation

Read the relevant docs before editing so new text matches the exact tone,
heading structure, and terminology of the repo. Use this map (aligned with
`mkdocs.yml`):

| Changed area | Documentation to inspect |
| --- | --- |
| `data/repository.py`, `models.py`, `app_data.py`, `file_path_manager.py`, `set_settings.py` | `docs/architecture/data-and-storage.md`, `docs/guides/state-and-persistence.md` |
| `data/csv_processor.py`, `data/set_naming.py`, `ui/screens/import_export_control.py` | `docs/guides/import-export.md` |
| `data/srs.py`, `data/review_service.py`, `ui/screens/review_*.py`, `ui/components/review_charts.py`, `ui/review_preferences.py` | `docs/concepts/daily-reviews.md` |
| Learning queue, mastery rules, `answer_diff.py`, `example_sentence.py`, `ui/learn_preferences.py` | `docs/concepts/learning-algorithm.md` |
| `ui/router.py`, `route_paths.py`, `route_url.py`, `route_registry.py`, `navigation.py`, `inplace_search.py` | `docs/architecture/routing-and-screens.md`, `docs/guides/navigation.md`, `docs/concepts/routing.md`, `docs/guides/adding-a-screen.md` |
| `ui/chrome_config.py`, `app_chrome.py`, `app_drawer.py`, `body_registry.py`, `routable_screen.py` | `docs/concepts/chrome-and-wrappers.md`, `docs/concepts/body-registry.md` |
| `ui/layout_tokens.py`, `layout_metrics.py`, `layout_host.py` | `docs/guides/layout.md` |
| `ui/components/*`, `ui/screens/*` | `docs/concepts/ui-components.md` (only for new/changed reusable patterns or contracts) |
| `app.py`, startup/migrations/demo seeding | `docs/architecture/startup.md` |
| New public module in `src/learning_app/` | Add page in `docs/reference/` + wire into `mkdocs.yml` `nav:` + check Google-style docstrings for `mkdocstrings` |
| New repo-wide coding/UI/tooling guardrails | `AGENTS.md` |
| Major user-facing feature or updated UI workflow | `README.md` (only if user-facing overview/screenshots became stale) |

### What to Update (and What to Leave Alone)

- **Do update** stale statements that now contradict the code (for example,
  changed return values, new validation errors, new layout tokens in
  `layout_tokens.py`, changed shortcut behavior, or updated CSV rules).
- **Do add** concise notes when a PR introduces a key new capability, token,
  constraint, or architectural invariant that future contributors or agents
  need to know.
- **Do not** narrate every bugfix commit in developer guides, duplicate API
  reference details already rendered by `mkdocstrings`, or rewrite unrelated
  sections.
- **Mermaid diagrams:** follow `AGENTS.md` and `tests/test_docs_mermaid.py` —
  prefer compact `flowchart LR` with at most 5 short nodes; use `flowchart TD`
  only for branching flows that genuinely need > 5 steps.

## Step 3: Check and Update `CHANGELOG.md`

Inspect `CHANGELOG.md` under `## [Unreleased]`:

- Follow [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) sections:
  `### Added`, `### Changed`, `### Fixed`.
- **Never** bump `project.version` in `pyproject.toml` or create a new
  versioned `## [x.y.z]` section unless the user explicitly asked for a
  release.
- Add concise, user-facing bullets for notable new features, behavior changes,
  or user-impacting fixes introduced by this PR:
  - Group closely related fixes into clear bullets instead of listing every
    small commit.
  - Check whether an existing `[Unreleased]` bullet already covers the feature
    (if a PR fixes a bug in an already-unreleased feature or refines it, either
    update the existing bullet or add a focused bullet under `### Fixed` /
    `### Changed` — avoid duplicate entries).
  - Skip purely internal tests, lint-only cleanups, and developer skill files.

## Step 4: Verify Documentation Build & Tests

Run the exact documentation checks enforced by CI:

```bash
NO_MKDOCS_2_WARNING=1 uv run mkdocs build 2>&1 | tee /tmp/mkdocs.log
uv run pytest tests/test_docs_mermaid.py -q
```

Check `/tmp/mkdocs.log` to ensure:
- **Zero** non-griffe warnings (no broken links, missing nav entries, or
  invalid `mkdocstrings` references):
  ```bash
  ! (grep -E '^WARNING -' /tmp/mkdocs.log | grep -Ev 'griffe:.*No type or annotation')
  ```
- **Zero** new `griffe` warnings on any Python file whose docstrings you edited.
- If any `.py` file was edited (e.g., docstring fixes), also run:
  ```bash
  uv run ruff check $(git diff --name-only main...HEAD -- '*.py')
  ```

## Step 5: Report Summary

Conclude with a concise summary split into:
1. **Updated documentation** — exact files edited and why each change was made.
2. **`CHANGELOG.md`** — what was added/updated under `## [Unreleased]` (or why
   no entry was needed).
3. **Reviewed & already up to date** — docs checked against the diff that
   required no edits.
4. **Verification** — results of `mkdocs build` and `tests/test_docs_mermaid.py`.
