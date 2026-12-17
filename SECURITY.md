# Security

## Reporting a vulnerability

Please report it privately, with GitHub's [Report a vulnerability](https://github.com/a115/commodities/security/advisories/new) button on the Security tab, not in a public issue. Say which version, what you did and what happened. We will reply in the advisory, and credit you when the fix is released, unless you would rather we didn't.

A wrong answer that is not a security problem, such as a rule we have wrong, is best as an [issue](https://github.com/a115/commodities/issues), with a link to where the rule is written.

## Supported versions

Fixes go into the latest release only. The library has no dependencies apart from Python, and timezone data on Windows.

## How the package is built

Each release is built and published to PyPI by the `Release` workflow in this repository, from a tagged commit on `main`, after every test has passed. PyPI trusts that workflow by name, so there is no upload token to steal, and each package carries an attestation that traces it to the run that built it. The actions it uses are pinned to exact commits.
