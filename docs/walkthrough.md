# Walkthrough

Each part explained in plain words, added when the part is built.

## Part 0: the layout

- `docrecall/` holds the code, `tests/` proves it works, `docs/` explains it.
- `pyproject.toml` lists the libraries the project needs. `uv` reads it and installs them.
- `.gitignore` lists what must never be committed: API keys, PDFs and temporary files.
- Branches: `main` for finished releases, `develop` for the work so far, one branch per part.
