# Sparkles Vast CLI security maintenance

**Keywords:** Vast CLI, vastai, managed fork, security update, Pillow 13, cryptography 51, invoice PDF, qualification, immutable provenance

This maintained fork starts at upstream `v1.11.0`, commit
`4727235e75470ab26b231c1bdb1415f6ca815d1d` (branch `sparkles-security-v1.11`;
the previous base `v1.10.0`, `a357b331fdebc4c137dd11be853e1290bdc27c9a`, stays
on `sparkles-security-v1.10` for rollback). It retains the upstream MIT
license and package version `1.11.0`. Upstream derives its version from the Git
tag through poetry-dynamic-versioning; the fork replaces that with a static
`version` in `pyproject.toml`, so every rebase must set it, and the
`vastai>=X.Y.0,<X.(Y+1)` bound in `tests/pyproject.toml`, to the new base tag.
It is patched Sparkles source, not the
official PyPI wheel. Installers must pin a full fork Git commit, retain PEP 610
`direct_url.json`, and record the wheel hash and complete resolved dependency
graph. A package version alone does not identify this build.

The fork uses `aiodns` 4 and `pycares` 5 for asynchronous DNS, `cryptography` 51
for TLS support and `pycryptodome` 4 for serverless signature checks.
The optional invoice renderer uses `reportlab` 5 and Pillow 13. Borb 3.0.9 has
case-colliding wheel entries on macOS and enables usage telemetry. Render each
invoice once locally, then save identical bytes to both filenames. Preserve
the 18/30 row page boundaries and floor each amount to cents before summing.
Tests use `pypdf` 7 to check the rendered file. API key files close
through context managers. Production archive behavior remains gzip; stale
tests now assert that existing contract.

The new PDF suite checks empty invoices, first-page and later-page boundaries,
embedded images, final row text, both output filenames and exact monetary
totals using independent pypdf parsing. Local qualification includes PDF/archive
tests and treats warnings as errors. The retained invoice module has no CLI or
SDK caller and is maintained on a best-effort basis. Install `vastai[pdf]` to
use it directly. Wheel qualification installs the PDF extra explicitly.
Both Poetry lockfiles include test-only
dependencies; production installs must omit development dependencies.
Inherited GitHub workflow files stay unchanged for upstream merges; Actions is
disabled on this fork. Local fleet hooks and qualification own validation.

## Qualify a replacement

The Linux helper below automates wheel construction, build/test receipts and
the complete offline suite. Source must be clean and committed; artifact directory must be new. It retains
evidence on failure and never installs or selects the production environment.

```bash
bash scripts/qualify-security-patch.sh /var/lib/sparkles-update/vast-qualification-NEW
```

1. Start with a clean, immutable upstream tag. Compare its metadata and retained
   API behavior with this patch; never assume an unchanged version means an
   unchanged source tree.
2. Refresh both Poetry locks using Poetry 2.5.1. Run `poetry check --lock` in
   the root and `tests` directories. Run the fork's changed Python files through
   Ruff. Build a wheel using the declared Poetry Core backend and record the
   actual build-tool versions and wheel SHA256.
3. Test the installed wheel from an empty working directory with pytest's
   `--import-mode=importlib`, Python 3.12 and `-W error`. Include the complete
   `tests` directory, excluding `tests/pip_install`, `tests/live` and
   `tests/integration`; root pytest defaults also exclude live/integration
   markers. The tests use synthetic credentials. Run with networking disabled
   and loopback enabled on Linux (`unshare --net`, then `ip link set lo up`)
   so qualification cannot allocate provider resources. Retain JUnit output
   and the full test dependency graph.
4. Render synthetic invoice PDFs with Poppler. Inspect an empty invoice, first
   page, page-boundary case and final page of a multipage invoice. Text/image
   parsing alone does not establish correct visual layout.
5. Audit the complete resolved production graph; audit failures and skipped
   packages block selection. Probe CLI help and read-only provider pagination
   as an actual consumer UID. Never rent an instance for an update probe.
6. Before selecting a new runtime, promote and verify the physical Rust burst
   parser that consumes its output. Retain the previous environment and an
   immutable installation receipt; use a new fixed-path environment rather
   than moving a virtualenv with absolute shebangs. Verify installed Git
   provenance, graph, CLI behavior and read-only payload after selection.

This recipe records qualified artifacts and tools. It does not promise
bit-for-bit reproducible wheels.

## Rebase onto a new upstream release

Keep the old branch untouched so the move is reversible; never rebase it in
place, stash, or delete it.

1. Start from a clean worktree (`git status --porcelain` empty). Fetch the new
   tag and verify it is the upstream release commit.
2. Create `sparkles-security-vX.Y` from the tag and cherry-pick the fork range:
   `git switch -c sparkles-security-vX.Y vX.Y.0` then
   `git cherry-pick vOLD.0..sparkles-security-vOLD`. Resolve conflicts by
   reading both sides; drop a fork commit only when upstream now contains the
   same change, and record why in the commit range notes.
3. Prove the replay changed nothing but the base: the output of
   `git diff sparkles-security-vOLD HEAD` must equal `git diff vOLD.0 vX.Y.0`.
4. Review every upstream commit in `vOLD.0..vX.Y.0` for credential handling,
   file permissions, network calls and dependency changes.
5. Set the static `version` in `pyproject.toml` and the `vastai` bound in
   `tests/pyproject.toml` to the new tag, then run `poetry lock` and
   `poetry check --lock` with Poetry 2.5.1 in the root and `tests` directories.
   Without `--regenerate`, a lock refresh keeps every locked dependency version.
6. The clone's `remote.origin.fetch` pins each base tag so `/git-review` floors
   at it: `git config --add remote.origin.fetch '+refs/tags/vX.Y.0:refs/tags/vX.Y.0'`.
7. Commit the version, lock and doc changes, then qualify the new HEAD (above)
   on Linux. Consumers keep their current full-SHA pin until a qualified SHA
   from the new branch is pushed to the fork and selected.

Base history: `v1.10.0` (`sparkles-security-v1.10`), `v1.11.0`
(`sparkles-security-v1.11`; upstream added installer and `vastai set api-key`
key saving, which writes the key owner-only through a temp file renamed into
place, no conflicts with the fork).

## Retire the fork patch

Return to an official release when upstream permits an audited clean dependency
graph and its retained CLI, SDK and invoice behavior passes these checks.
Remove only repairs that upstream actually incorporates. Keep the regressions
and immutable provenance checks. Never restore vulnerable exact pins merely
to match upstream metadata.

Upstream checks so far:

- 2026-12-12: upstream 1.14.0 (published 2026-12-05) does not qualify and was
  not run. Its `pyproject.toml` still pins exact versions below this fork's
  security floor: `cryptography==49.0.0` (fork: 51), `pillow==12.2.0` (fork:
  Pillow 13) and `pycares==4.11.0` (fork: 5). The sdist is
  `vastai-1.14.0.tar.gz`, sha256
  `32daeae17eb3b52361a822da4aebf5fa377edd6d93cd3312bd0a76e60d0f5fdf`. Every
  source file this fork changed still differs from it, so none of the repairs
  can be dropped yet. Re-check at the next upstream release; the first step is
  these three constraints, before any wheel is built.

## Dependency checks during a rebase

- The synchronous API client uses `requests`. Machine commands also call
  `urllib3` directly for warning handling. Async and serverless clients use
  `aiohttp`, and the serverless backend uses `anyio` for async file access.
  Remote deployment annotations import `Unpack` from `typing-extensions`.
- The CLI uses `argcomplete` for shell completion and `rich` for benchmark
  displays. The tests project gets Rich through its local SDK dependency.
  Search preprocessing in `vastai/utils.py` uses `pyparsing`. Both billing
  entry points parse dates with `python-dateutil`.
- The root dev group and the tests project use `pytest-asyncio` to run async
  client tests. For local coverage, both environments provide `pytest-cov`
  for `pytest --cov=vastai`. Keep release qualification on its prescribed
  command so the offline collection and execution counts remain comparable.
- TLS tests generate certificate fixtures with `cryptography` in
  `tests/conftest.py`. Both environments need `pyOpenSSL` for tests in
  `tests/serverless/test_client_ssl.py` that check the certificate chain.
  Invoice tests use `pypdf` to read the generated PDFs independently.
