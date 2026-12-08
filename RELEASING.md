# Releasing

Releases are cut from `main` by pushing a signed tag. `.github/workflows/release.yml` then:

1. checks that the tag matches the version in `pyproject.toml` and `src/veilkeep/__init__.py`;
2. builds the sdist and wheel with `uv build` and smoke-tests the wheel;
3. attests build provenance for the files;
4. publishes them to PyPI through trusted publishing (no API token is stored anywhere);
5. creates the GitHub release with the same files and generated notes.

## Steps

1. Bump the version in `pyproject.toml` and `src/veilkeep/__init__.py`, move the CHANGELOG's
   Unreleased entries under the new version, and merge that through a pull request.
2. Tag and push from an up-to-date `main`:

   ```bash
   git tag -s v0.3.0 -m v0.3.0 && git push origin v0.3.0
   ```

3. Approve the `pypi` environment deployment if the environment requires a reviewer.

## One-time PyPI setup (owner)

On PyPI, add a pending trusted publisher (Account settings, Publishing) with: project
`veilkeep`, owner `sp1thas`, repository `veilkeep`, workflow `release.yml`, environment
`pypi`. In the GitHub repository settings, create the `pypi` environment (optionally with a
required reviewer and a `v*` tag rule).

Verify a downloaded file's provenance with `gh attestation verify <file> --repo sp1thas/veilkeep`.
