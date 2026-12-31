# Contributing to Word Learning Application

Thank you for considering contributing to **Word Learning Application**!

## Getting Started

1. Fork the repository and clone your fork.
2. Install [uv](https://docs.astral.sh/uv/) (Python 3.12 or 3.13 is required).
3. Install dependencies and run the app:

```bash
uv sync --all-groups
uv run flet run .
```

Developer documentation (architecture, routing, layout tokens, persistence, and learning algorithms) is available in `docs/` and online at [bartoszkog.github.io/my-first-learning-app](https://bartoszkog.github.io/my-first-learning-app/).

## Before Opening a Pull Request

Please make sure all CI checks pass locally before opening a PR:

```bash
# Run the test suite
uv run pytest

# Lint changed Python files
uv run ruff check <changed_files>

# Verify documentation builds with no broken links or new warnings
uv run mkdocs build
```

### Pull Request Guidelines

- **Discuss large changes first:** For major new features or architectural changes, please open an issue before writing a lot of code so we can align on the design.
- **Keep PRs focused:** One logical fix or feature per PR makes review much faster.
- **Update `CHANGELOG.md`:** For user-visible changes, add a concise entry under `## [Unreleased]`. Do not bump `project.version` in `pyproject.toml` in feature or bugfix PRs.
- **Mobile wheel compatibility:** Do not bump pinned versions of `pydantic`, `sqlmodel`, `SQLAlchemy`, `greenlet`, or `pandas` in `pyproject.toml` unless compatible mobile wheels are confirmed on `pypi.flet.dev`.
- **Storage paths:** Always resolve user files, SQLite database paths, and TTS cache files through `FilePathManager`, never CWD-relative paths.
- **Responsive UI:** Test UI changes on both narrow mobile widths (e.g. `360x800`) and desktop widths. Prefer `ft.ListView(expand=True)` over scrollable `ft.Column` for dynamic lists.

## License & Contributor License Agreement (CLA)

- This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0-or-later)** — see [LICENSE](LICENSE).
- Before a pull request from an external contributor can be merged, you must confirm that you have read and agree to the [Contributor License Agreement (CLA.md)](CLA.md) by checking the CLA box in the pull request template.

## Security Issues

Please do **not** report security vulnerabilities in public GitHub issues. See [SECURITY.md](SECURITY.md) for private reporting instructions.
