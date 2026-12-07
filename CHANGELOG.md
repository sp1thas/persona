# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- MIT licence and package metadata (authors, keywords, classifiers, project URLs).
- SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md and this changelog.
- GitHub Actions: CI on Linux, macOS and Windows (ruff, mypy, pytest), `pip-audit` and CodeQL, with actions pinned by SHA.
- Dependabot for uv and GitHub Actions; issue forms and a pull request template.
- ruff and mypy configuration; dev dependencies `ruff`, `mypy`, `types-pyyaml`.

### Changed
- Narrowed optional paths and chained `SystemExit` errors so mypy and ruff pass (no behaviour change).

## [0.1.0]

Initial public release.
