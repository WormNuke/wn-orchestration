# Changelog

All notable changes are listed here, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The project intends to follow [Semantic Versioning](https://semver.org/) once a release is published.

## 0.1.0 — 2026-12-15

### Added

- Added strict versioned JSON workflows, dependency layers and bounded worker threads.
- Added targeted branch reruns, automatic worker sizing, ready-task dispatch, readable status and compact JSON summaries.
- Added checkpoint checksums with read support for the original checkpoint schema.
- Added local atomic snapshots, writer exclusion, per-task attempts and explicit recovery.
- Added a Python action registry and CLI commands for validation, execution, status and resume.
- Added a three-task process termination demonstration and a parallel join example.
- Added synthetic regression, context preparation and resumable engineering applications.
- Added installed-wheel tests, manually triggered Windows and Linux CI, and operator documentation.
- Exported the `Registry` type for annotations in custom applications.

### Fixed

- All three application examples accept Windows 8.3 working directory names while still rejecting redirected artifact directories.
- Resume now raises `StateError` for a missing writer lock and leaves the workspace untouched.
- The competing-writer test now waits for explicit task readiness and holds the writer until interruption.
- Resume now checks attempt limits before dispatch or rerun invalidation. Example setup can reuse a directory created by an interrupted attempt.
- File reads and log appends check descriptor identity. Windows snapshot replacement retries temporary sharing conflicts. Filesystem diagnostics omit absolute paths.
