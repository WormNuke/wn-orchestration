# Contributing

Use synthetic examples and write documentation and user-facing messages in English. Before opening an issue, check the [security policy](SECURITY.md) for confidential reporting instructions.

## Scope

Contributions can improve scheduling, recovery, tests, portability, documentation and diagnostics. New application examples should use synthetic inputs, fixed workspaces, explicit actions and a check of the generated artifacts in `tests/accept.py`. Keep remote executors, shell actions, provider clients and model runtimes outside the core. By submitting a contribution, you agree that it may be distributed under the project's [MIT license](LICENSE).

## Development loop

Use Python 3.11 or newer with venv and pip. The package has no runtime dependencies. The PEP 517 backend is `uv_build`. With uv 0.13.10 installed locally, build and test without an index.

```sh
uv build --offline
python -I -B tests/accept.py
```

The acceptance script creates a disposable environment, copies the wheel, examples and tests outside the tree, installs offline and exercises the installed CLI. For a fast iteration with a newly installed wheel, run `python -B -m unittest discover -s tests -v`. Rebuild and reinstall after changing the package. Optional local checks are `ruff check src examples tests` and `ruff format --check src examples tests`.

Keep the runtime standard-library-only. Add regression tests for recovery, invalid inputs and filesystem boundaries when affected. Preserve stable exit codes and reject unknown fields. Document changes to the workflow format, recovery contract and release notes. Include test platforms and any skipped cases in the review request.

## Review and CI

Run tests locally on code you trust. Maintainers review changes to workflows, packaging and test scripts before merging. The verification workflow runs only when a maintainer selects `main` and starts it manually. It does not run pull request code or accept caller-supplied checkout references.

## Before submitting

- [ ] Include a test for the behavior and its failure mode. State which platforms you tested and which checks skipped.
- [ ] Check formatting, lint and installed-wheel acceptance.
- [ ] Check examples, tests, logs and commit metadata for private information.
- [ ] Update the relevant documentation and changelog.
- [ ] Verify contribution rights, licenses and notices.

Submit only material you have the right to contribute. Identify upstream licenses and required notices. Keep generated distributions, workspaces, private data and machine-specific configuration out of commits. Follow the [code of conduct](CODE_OF_CONDUCT.md) and [security policy](SECURITY.md).
