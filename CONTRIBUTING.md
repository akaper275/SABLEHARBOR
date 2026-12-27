# Contributing to Sable Harbor

This repository contains the `sable-harbor-env` Python simulator (`environments/enterprise/`) and the synthetic seven-business company archive (`docs/`, `enterprise/`, `geospatial/`, `industrial/`, `blackridge/`, `db/`, `audit_suite_web/`).

## Setup

Root repository checks require Python 3.11.4+, `uv`, and `make`:

```bash
make bootstrap
make check-fast
```

For `environments/enterprise/` alone (Python 3.11+):

```bash
pip install -e './environments/enterprise[gym,strategic,server,test]'
pytest environments/enterprise/tests -q
```

## Checks by area

Run `make help` for all targets, or see [tools/ci/README.md](tools/ci/README.md) for full CI details.

| Area | Command |
|---|---|
| Simulator (`environments/enterprise/`) | `pytest environments/enterprise/tests -q` |
| Root Python, lint, types, Wiki links | `make check-fast` (or `make ci` for the full suite) |
| Wiki pages (`docs/wiki/`) | `make check-wiki` (see [tools/ci/README.md](tools/ci/README.md) for Chromium visual checks) |
| Audit workspace web UI (`audit_suite_web/`) | `make audit-workspace-web` |
| Geographic adjudication (`geospatial/`) | `make check-geo-review` |
| Business & operating models | `make check-operations` |
| Canon, governance, org charts, catalogs | Validators listed in [MAINTAINERS.md](MAINTAINERS.md) |

## Rules

- Edit sources and generators, not generated PDFs, `institutional_catalog.json`, `institutional_catalog.sqlite3`, approved brand artwork, or source-locked releases.
- Preserve company names, dates, figures, decision states (`LOCKED`, `PROVISIONAL`, `OPEN`), and existing file paths or section anchors during prose or formatting cleanups.
- Stage new Markdown before rebuilding the catalog (`tools/documents/build_institutional_catalog.py` indexes Git-tracked files), then run `uv run python scripts/validate_reader_navigation.py`.

## Pull requests

Branch from `main`, keep unrelated formatting out of the diff, and list the checks you ran in the PR description.

Maintainer authority, publication steps, and release rules are in [MAINTAINERS.md](MAINTAINERS.md). Report sensitive issues privately per [SECURITY.md](SECURITY.md); reuse terms are in [LICENSE.md](LICENSE.md).
