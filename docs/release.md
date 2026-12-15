# Verify a release

The distribution pair consists of `wn_orchestration-0.1.0.tar.gz` and `wn_orchestration-0.1.0-py3-none-any.whl`. The repository's `SHA256SUMS` lists hash values relative to the project root. It is kept outside both archives to avoid self-reference.

## Check artifacts

Save [SHA256SUMS](https://github.com/WormNuke/wn-orchestration/releases/download/v0.1.0/SHA256SUMS) alongside the `dist/` directory. Compare it with the manifest from a trusted commit. On Linux, run `sha256sum -c SHA256SUMS`. On Windows, compare `Get-FileHash -Algorithm SHA256 dist\wn_orchestration-*` with the manifest. Checksums detect differing bytes. They do not authenticate the publisher or the manifest.

## Reproduce the build and offline acceptance

Use Python 3.11+ with venv, ensurepip and pip. The reference build uses uv 0.13.10 with its built-in backend. From a clean checkout with that tool already installed, run the following.

```sh
uv build --offline
python -I -B tests/accept.py
```

Use `python3` on Linux as needed. If you already have the wheel in `dist/`, omit the build step. Installation and execution do not need a package index. A different build backend version may produce different archive bytes.

The acceptance script creates a disposable environment without the source package, installs the wheel with the index and cache disabled, runs `pip check`, tests the CLI and verifies interruption and recovery. It checks regression metrics, context digests and the engineering retry log. OS-specific checks can skip when the platform or privileges do not support them.

## Inspect before sharing

List both distributions with `python -m tarfile -l dist/wn_orchestration-0.1.0.tar.gz` and `python -m zipfile -l dist/wn_orchestration-0.1.0-py3-none-any.whl`. Compare every member with the approved inventory. Verify the wheel RECORD, package metadata, MIT notice and console entry point. Exclude local workspaces, caches and private data.

```sh
gitleaks dir . --redact --max-archive-depth 3
gitleaks git . --redact --log-opts="--all"
bandit -r src examples tests
```

Review findings and unpacked files manually. Check the approved author and committer identity, hidden files, outgoing history and runner output for private identifiers.

## Maintainer checklist

- [ ] Review the exact source commit, third-party attribution and public documentation.
- [ ] Verify the wheels and source archive against the checksums. Test the installed package on Windows and Linux.
- [ ] Review changes to CI and all code that runs during builds and tests. The optional GitHub-hosted workflow downloads tools and build dependencies. Select only reviewed `main` and check available runner minutes before dispatch. When updating an action, verify the full commit SHA against the official upstream release and review the diff before merging.
- [ ] Verify private reporting access and notifications before announcing a release. See the [security policy](../SECURITY.md).
- [ ] Review the [release notes](release-notes.md), tag and distribution channels independently. No workflow publishes artifacts.
