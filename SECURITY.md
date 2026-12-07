# Security policy

## Reporting a vulnerability

Please report vulnerabilities **privately** through GitHub: open this repository's **Security** tab and choose **Report a vulnerability**. Do not open a public issue or pull request for a suspected vulnerability, and never include real personal data in a report; use fake values.

What to include: affected version or commit, steps to reproduce, impact, and any suggested fix.

## What to expect

- Acknowledgement within 5 working days.
- An initial assessment (accepted, needs more information, or not a vulnerability) within 14 days.
- Coordinated disclosure: we aim to ship a fix and publish an advisory within 90 days of the report. If a fix needs longer we will tell you why, and we will credit you in the advisory unless you prefer otherwise.

## Supported versions

The project is pre-beta. Only the latest commit on `main` is supported until the first beta release; after that, the latest minor release.

## Scope and known limitations

Veilkeep runs locally over stdio and has no network surface. Its job is to keep real names out of what AI apps see, so reports in these areas are especially welcome:

- files created with permissions that are too open (vault, outbox, state, config)
- ways for a tool call to read or leak vault values, including in work mode
- tokenisation misses that let real names reach topic files
- path handling, markup or front-matter injection through tool arguments

Known limitations are documented in [docs/security.md](docs/security.md) (for example, work mode is enforced by the host app's flag, and pseudonymisation does not hide identifying context). Several are tracked as open issues. Out of scope: vulnerabilities in third-party dependencies with no demonstrated impact here (please report those upstream) and anything that requires an attacker who already has your user account.
