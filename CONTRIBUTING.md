# Contributing to ClamAV ICAP

[Back to README](README.md) · [Security policy](SECURITY.md)

Contributions should preserve the security boundaries of the scanner and the
separate Oracle APEX components. Prefer small, focused, reviewable changes and
tests that exercise the behavior being changed.

## Development prerequisites

Use a supported Linux development environment, Git, Bash, Python 3 (standard
library), Node.js 24 LTS (APEX tests), Docker Engine, Compose v2 and Buildx,
ShellCheck, actionlint, curl, jq, SHA-256 tooling and zip (encrypted archive
fixture). GitHub CLI is optional for pull requests and release verification.
The native CI runners are Ubuntu 26.04 on AMD64 and ARM64. Tool versions and
checksum pins used by CI are in the [workflows](.github/workflows/) and
[testing guide](docs/testing.md).

Do not put live deployment settings, API tokens, private keys, production
upload content or real user data into the repository, build context, test
fixtures or logs. Use the harmless EICAR test fixture where a detection is
required.

## Branch and pull request workflow

1. Start from a clean, current default branch. For example:

   ```bash
   git switch main
   git pull --ff-only origin main
   git switch -c docs/example-change
   ```

2. Make narrowly scoped changes. Use meaningful branch names such as
   `feat/...`, `fix/...`, `docs/...`, `security/...` or `build/...`.
   Keep source, tests and relevant documentation in sync.
3. Run the applicable checks below, inspect the staged diff and ensure the
   working tree contains no unintended files. Use descriptive commit messages
   such as `fix: reject invalid scan limits` or `docs: clarify deployment gate`.
4. Push the branch and open a pull request targeting `main`. Describe the
   problem, changes, testing performed, limitations and any security or
   compatibility impact. Do not publish images, move release tags or bypass
   required checks as part of a PR.
5. Review the [CI and security checks](docs/testing.md#github-actions).
   Require the stable `CI required` gate; keep the legacy `build` compatibility
   requirement during the branch-protection transition if still configured.
   Review the refreshed-image security jobs for runtime/tooling changes.
   Documentation-only PRs may intentionally not trigger the path-filtered
   security workflow. Never treat an unexpected skipped check as success.
6. Prefer squash merging and delete the merged feature branch. Fetch the
   resulting default-branch commit and review its full integration and
   security runs. The pre-squash PR commit is not the release commit.

## Local verification

From the repository root, run the standard local checks:

```bash
actionlint -color
python3 -B -m unittest discover -s tests -p test_unit.py -v
python3 -B -m unittest discover -s tests -p 'test_release*.py' -v
python3 -B -m unittest discover -s tests -p test_security.py -v
python3 -B -m unittest discover -s tests -p test_repository.py -v
node --test apex/plugin/tests/*.test.cjs apex/test-app/tests/diagnostics.test.js
for script in scripts/*.sh tests/*.sh; do
  bash -n "$script" || exit 1
done
shellcheck -x scripts/*.sh tests/*.sh
python3 tests/test_compose.py
python3 -B tests/check_build_context.py
git diff --check
```

The Compose model and build-context checks require Docker tooling; they do not
start the scanner service. See the [testing guide](docs/testing.md) for native
image builds, disposable integration and operations tests, and security scans.
The operations suite deliberately kills managed processes and can recreate
containers and remove test volumes. Never run it against a production service;
use a dedicated project, image and free localhost port.

Do not weaken the upload policy, scanner assertions, vulnerability checks or
release identity verification to get a green run. Report environmental blockers
(such as a signature CDN limit) rather than silently skipping coverage.

## Project-specific changes

- Runtime changes: review the [architecture](docs/architecture.md),
  [configuration](docs/configuration.md) and
  [deployment](docs/deployment.md) guides. A new runtime file must be explicitly
  included in the Dockerfile and matching build-context allowlist and tests.
- APEX changes: follow the [plug-in source and export instructions](apex/plugin/README.md)
  and [test application guide](apex/test-app/README.md). Preserve source/export
  consistency, independently version the plug-in when appropriate, and
  validate APEXlang and native behavior in a non-production workspace.
- Workflow/dependency changes: pin external Actions to full commit SHAs with
  release comments; update tool checksums with versions; preserve read-only
  default permissions and narrow release write permissions. See
  [maintenance](docs/maintenance.md).
- Documentation changes: use accurate commands, synthetic values and relative
  links; distinguish tested behavior from requirements or unknown conditions.

## Review checklist

- [ ] Scope, compatibility and security consequences are clear.
- [ ] No secrets, private data, unrelated generated files or deployment state.
- [ ] Tests cover the change; failures and unavailable checks are documented.
- [ ] Documentation, examples and APEX distributables remain consistent.
- [ ] Runtime, scan and release gates are preserved.
- [ ] Actual ORDS/APEX upload enforcement is verified separately where relevant.

## Releases and reporting

Maintainers publish stable releases from the exact validated default-branch
commit, using the [release procedure](docs/releasing.md). A successful PR is
not evidence of published images or production readiness. Refer to
[verification](docs/verification.md) for application acceptance requirements.

Use [Issues](https://github.com/jariolaine/clamav-icap/issues) for ordinary
bugs and feature requests. Report vulnerabilities through the private channel
described in [SECURITY.md](SECURITY.md), not public issues or PRs.
Contributions to this project are licensed under the [MIT License](LICENSE);
preserve relevant third-party license notices.
