# Security policy

## Report a vulnerability privately

For version 0.1.x, use [GitHub Private Vulnerability Reporting](https://github.com/WormNuke/wn-orchestration/security/advisories/new) when enabled. You can also open **Security and quality** in the repository, select **Advisories**, then **Report a vulnerability**. Sign in to GitHub to submit the report.

If the form is unavailable, do not open a public issue or pull request with sensitive details. During private review, use the private channel through which you received access. Maintainers should verify that the reporting form and notifications work before announcing a public release.

Include the affected version, Python version, operating system, required privileges, a minimal synthetic example and the observed impact. Exclude credentials, identifying data, machine paths, and real workflow files, logs or checkpoints. Maintainers should acknowledge the report privately, reproduce it with synthetic data, add a regression test and coordinate disclosure.

## Trust boundaries

Use a private local directory owned by one trusted account. Keep its contents and ancestors out of reach of untrusted writers. Avoid privileged accounts, shared writable folders and network filesystems. Files are plaintext. Monitor disk space and remove unneeded runs only after work has stopped.

- **Workflow input.** The CLI exposes only `record` and `noop`. Definitions cannot supply commands, imports or output paths. The runner checks identifiers, file sizes, paths, graph structure, action names, worker counts and built-in delays.
- **Handlers.** Registered Python actions are trusted code with all the privileges of the hosting process. Registration limits which actions a document can select. It provides no security sandbox, access control or hard timeout. Expose only handlers safe for the inputs and combinations the workflow can choose.
- **Storage.** The runner checks path components and rejects symlinks, Windows reparse points and hard-linked files. It checks file identity on reads and log appends. File checks and opens are separate operations. Hostile replacement of directories or files is outside the trust model.
- **Recovery.** SHA-256 helps detect accidental corruption and definition mismatches. The checksum does not authenticate a snapshot. Anyone who can write the workspace can recompute it, restore older data or supply a compatible schema 1 checkpoint without a state checksum. The OS lock coordinates cooperating writers only.
- **External effects.** A crash may cause an action to run again. Review [recovery semantics](docs/recovery.md) before retrying.

The example policy and source checks illustrate a few checks on synthetic fixtures. They cannot establish that real documents or programs are safe.

## Automation

The verification workflow accepts manual dispatch on `main` only. Maintainers must review changes before merging, including workflow definitions, build configuration and test scripts. The workflow uses GitHub-hosted runners, full commit pins, read-only repository contents and no repository secrets. It has no publishing step. Avoid copying unredacted runner output into issues.
