# Releasing

1. Move the `Unreleased` notes in `CHANGELOG.md` under the new version and date.
2. Set the version in `pyproject.toml` and `src/spark_explain/__init__.py`.
3. Regenerate what depends on it: `python examples/generate.py` and
   `spark-explain catalog docs -o docs/catalog.md`, then run `python -m pytest`.
4. Commit, push, then tag and push the tag:

   ```bash
   git tag v1.0.1
   git push origin v1.0.1
   ```

The `release` workflow checks that the tag matches the version, builds the sdist and
wheel, installs the wheel in a clean environment and runs `catalog check --strict` and a
sample log with it, then publishes to PyPI - once publishing is switched on (below).
Until then the `publish` job is skipped, not failed.

## One-time PyPI setup

Publishing uses [trusted publishing](https://docs.pypi.org/trusted-publishers/): PyPI
accepts the upload because it comes from this repository's workflow, so no API token is
stored anywhere. Before the first release, a maintainer adds a publisher on PyPI (for a
new project, a "pending publisher") with:

| Field | Value |
| --- | --- |
| Owner | `asharma3227` |
| Repository | `spark-explain` |
| Workflow | `release.yml` |
| Environment | `pypi` |

and creates an environment named `pypi` in the repository settings (Settings >
Environments), optionally with required reviewers so each upload needs an approval.

Then switch publishing on: add a repository variable `PYPI_PUBLISH` with the value
`true` (Settings > Secrets and variables > Actions > Variables). To publish a version
that was tagged before that, re-run its `release` workflow from the Actions tab.
