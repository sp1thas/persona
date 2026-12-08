# Releasing

Releases are cut from `main` by pushing a signed tag. `.github/workflows/release.yml` then:

1. refuses a lightweight tag or a tag whose signature GitHub does not verify;
2. checks that the tag matches the version in `pyproject.toml` and `src/veilkeep/__init__.py`
   (PEP 440 equivalence, so `v0.9.0-beta.1` matches `0.9.0b1`);
3. runs `pip-audit` on the runtime dependencies and stops on any known vulnerability;
4. builds the sdist and wheel with `uv build` and smoke-tests the wheel;
5. writes a CycloneDX SBOM (`veilkeep-<version>.cdx.json`) and takes the release notes from
   the version's CHANGELOG section (the build fails if there is none);
6. attests build provenance for the package files and the SBOM;
7. publishes the package to PyPI through trusted publishing (no API token is stored anywhere),
   when the `PUBLISH_PYPI` repository variable is `true`;
8. creates the GitHub release with the package files and the SBOM, marked as a pre-release
   for alpha, beta and rc versions.

## Steps

1. Bump the version in `pyproject.toml`, `src/veilkeep/__init__.py` and `server.json` (PEP 440, e.g.
   `0.9.0b1`; in `server.json` the package `version` is the same and the top-level `version` is
   its semver spelling, `0.9.0-beta.1`; `tests/test_listings.py` checks they agree), move the
   CHANGELOG's Unreleased entries under `## [0.9.0b1]`, update
   `docs/upgrading.md` if anything needs action from users, and merge that through a pull
   request.
2. Tag and push from an up-to-date `main`:

   ```bash
   git tag -s v0.9.0-beta.1 -m v0.9.0-beta.1 && git push origin v0.9.0-beta.1
   ```

3. Approve the `pypi` environment deployment if the environment requires a reviewer.
4. Once the release is on PyPI, publish the new version to the official MCP registry:
   `mcp-publisher publish` (see `docs/listings.md`).

## One-time PyPI setup (owner)

Publishing to PyPI is switched off until this is done: the `pypi` job runs only when the
repository variable `PUBLISH_PYPI` is `true` (Settings, Secrets and variables, Actions,
Variables). Without it a tag still produces the GitHub release with the SBOM and attestations.


On PyPI, add a pending trusted publisher (Account settings, Publishing) with: project
`veilkeep`, owner `sp1thas`, repository `veilkeep`, workflow `release.yml`, environment
`pypi`. In the GitHub repository settings, create the `pypi` environment (optionally with a
required reviewer and a `v*` tag rule).

Your signing key (GPG or SSH) must be added to your GitHub account as a signing key, or the
release stops at the first step.

Verify a downloaded file's provenance, the SBOM included, with
`gh attestation verify <file> --repo sp1thas/veilkeep`.
