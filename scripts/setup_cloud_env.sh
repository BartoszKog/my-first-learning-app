#!/usr/bin/env bash
# Shared cloud-sandbox bootstrap script for Antigravity Remote Agents (/env-setup)
# and Linux CI/cloud containers. Installs uv, project dependencies, matching
# flet-web + flet-mcp packages, and Playwright + Chromium for mobile UI audits.
set -euo pipefail

if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/0.8.22/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

if command -v sudo >/dev/null 2>&1 && [ -x "$HOME/.local/bin/uv" ]; then
  sudo ln -sfn "$HOME/.local/bin/uv" /usr/local/bin/uv || true
  sudo ln -sfn "$HOME/.local/bin/uvx" /usr/local/bin/uvx || true
fi

uv sync --all-groups --frozen --inexact

flet_version="$(uv run python -c 'import importlib.metadata as m; print(m.version("flet"))')"
uv pip install "flet-web==${flet_version}" "flet-mcp==${flet_version}" playwright

if ! uv run playwright install --with-deps chromium; then
  uv run playwright install chromium
fi
