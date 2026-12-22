---
title: "Pyright baseline and the historical Python version constraint"
date: 2026-12-22
type: test-result
status: complete
tags: [pyright, tooling, phase-6]
related:
  - "[Baseline investigation #567](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/567)"
  - "[Local and CI enforcement #520](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/520)"
  - "[Archived Python version decision](/docs-archive/DOCS-rag-foundry/ARCHITECTURE/adr-008-python-version-lock.md)"
---

# Why Python commits encounter unrelated Pyright errors

The [pre-commit hook](/.pre-commit-config.yaml) selects staged Python files.
With `pass_filenames: false`, a single matching file triggers `uv run pyright .`
over the checkout. Existing errors anywhere in that scope can block the commit.
With only Markdown staged, `uv run --no-sync pre-commit run pyright` reported
"no files to check" and skipped automatically. The [CI workflow](/.github/workflows/ci.yml)
has no equivalent Pyright step. A green CI run therefore says little about this check.

## Version history

Archived ADR-008 records dependency resolution failures when Python 3.13
was allowed while deployments used 3.12. It prescribed `>=3.12,<3.13`.
The imported MS6 baseline (`bd950b4`) already used `>=3.12` at the root.
The [current root manifest](/pyproject.toml) retains that wider range.
This history establishes a resolver problem. It cannot identify the cause
of an earlier Pyright failure in the predecessor project.

On December 22, [.python-version](/.python-version) and the
[standard-mode Pyright target](/pyrightconfig.json) both specified 3.12.
The Windows interpreter was 3.12.0. Installed Pyright 1.1.407 matched
[uv.lock](/uv.lock). The update notice for 1.1.414 establishes only that
another version was available. No upgrade or alternate interpreter was tested.

## Windows observations

| Diagnostic | Original checkout fecd806 | Clean worktree bd069d0 |
|---|---:|---:|
| Files analysed | 629 | 611 |
| Errors | 633 | 608 |
| Attribute access | 127 | 119 |
| Optional member access | 109 | 101 |
| Argument type | 91 | 86 |
| Call issue | 67 | 66 |
| Optional subscript | 61 | 61 |
| Missing imports | 59 | 59 |
| Optional call | 41 | 41 |
| Remaining errors | 78 | 75 |

Run from the root of each checkout with the same root environment.
The second command uses the absolute path to the first checkout's virtual
environment in the PowerShell variable `$venv`.

```powershell
uv run --no-sync pyright --outputjson .
& "$venv/Scripts/pyright.exe" --pythonpath "$venv/Scripts/python.exe" --outputjson .
```

The commits differ only in two deployment shell scripts. The first scan
included ignored Python captures under `DOCS/test_results/_raw/` and
historical audit scripts. The second used an explicit interpreter path.
The 25-error difference shows why checkout contents and invocation must
be recorded. Attributing every difference requires a file-level comparison.
Neither total is an approved threshold or a count of confirmed runtime defects.

The [archived configuration overview](/docs-archive/DOCS-rag-foundry/PROJECT_CONFIG_OVERVIEW.md)
describes a narrower source scope. The current configuration has no explicit
include or exclude list. Services also manage separate environments. On
December 8, #520 attributed 41 of 59 missing imports to service-local
`src` packages. The December 22 counts alone cannot confirm the same breakdown.

## Deferred Phase 6 investigation

1. Repeat at one commit on clean Windows and Linux checkouts. Record file
   lists, lockfiles, interpreter, checker and invocation. Compare diagnostics
   by path and rule before changing one variable at a time.
2. Compare root and service import resolution. Separate generated inputs,
   maintained tests and application code. Reconcile the supported Python
   range with actual deployment requirements before proposing a version change.
3. Triage remaining errors against source. Verify that a proposed check catches
   an incompatible signature change in an unchanged caller, permits an
   unrelated edit and skips Markdown-only commits.
4. Hand the evidence to #520 for a local and CI enforcement decision.
   The measurements authorize no hook bypass, suppression or dependency change.
