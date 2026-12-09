# Releasing

Releases are cut from `main` with a `v*` tag: either pushed from the command line (signed with
`git tag -s`, if you have a signing key) or created on the GitHub Releases page.
`.github/workflows/release.yml` then:

1. reports the tag's signature in the run summary (annotated and verified, annotated and not
   verified, or lightweight); it does not stop the release;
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
   for alpha, beta and rc versions. If the release already exists (created on the Releases
   page), it fills in the notes from the CHANGELOG and attaches the files instead.

## Steps

1. Bump the version in `pyproject.toml`, `src/veilkeep/__init__.py` and `server.json` (PEP 440, e.g.
   `0.9.0b1`; in `server.json` the package `version` is the same and the top-level `version` is
   its semver spelling, `0.9.0-beta.1`; `tests/test_listings.py` checks they agree), move the
   CHANGELOG's Unreleased entries under `## [0.9.0b1]`, update
   `docs/upgrading.md` if anything needs action from users, and merge that through a pull
   request.
2. Create the tag, one of two ways:
   - **Releases page:** Releases, Draft a new release, choose a new tag `v0.9.0-beta.1` on
     `main`, tick "Set as a pre-release" for alpha, beta and rc versions, and publish. Leave the
     notes empty; the workflow fills them in from the CHANGELOG and attaches the files.
   - **Command line**, from an up-to-date `main`:

     ```bash
     git tag -s v0.9.0-beta.1 -m v0.9.0-beta.1 && git push origin v0.9.0-beta.1
     ```

     Without a signing key, use `git tag -a` instead of `-s`.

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

Signed tags are optional. If you sign them, add the key (GPG or SSH) to your GitHub account as
a signing key so the run summary shows them as verified.

Verify a downloaded file's provenance, the SBOM included, with
`gh attestation verify <file> --repo sp1thas/veilkeep`.
