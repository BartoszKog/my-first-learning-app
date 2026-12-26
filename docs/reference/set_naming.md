# Set Naming

Source: `data/set_naming.py`

Shared helpers for learning-set suffixes (`_words.csv` / `_definitions.csv`),
title/subtitle capitalization (`capitalize_first`), internal storage basename
sanitization (`sanitize_file_name`), human-readable export filenames
(`build_export_file_name`), and deriving display-title suggestions from CSV
filenames (`title_from_file_name`).

See [Import and export](../guides/import-export.md) and
[Data and storage](../architecture/data-and-storage.md) for how these helpers
fit into the catalog and import/export flows.

::: learning_app.data.set_naming
