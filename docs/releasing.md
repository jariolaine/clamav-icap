# Releasing the project

[Back to README](../README.md)

Official images are published to `ghcr.io/jariolaine/clamav-icap` by the
`Publish container image` workflow when a stable GitHub Release is published.
A tag push alone does not publish an image. Pre-releases are skipped. The
release workflow publishes a shared Linux AMD64/ARM64 image index. Both
platforms must pass the same integration, operations and vulnerability gates.
The optional [Oracle APEX components](../apex/README.md) are distributed with
the project source and can also be attached as release assets.

## Repository and package settings

- Enable GitHub Actions and allow the pinned actions used by the workflows.
- Keep repository default workflow permissions read-only. The architecture-specific
  release jobs and final publishing job request `packages: write`, `id-token: write`,
  `attestations: write` and `artifact-metadata: write` in addition to `contents: read`.
- Require the GitHub Actions check `CI required` in the default-branch ruleset.
  During migration, keep the old `build` requirement until the new check is
  available and working, then replace it with `CI required`. The legacy job
  delegates to the new gate.
- The release preflight additionally requests `actions: read` to verify the
  exact default-branch CI run and its required job.
- Restrict creation of stable release tags to trusted maintainers and prevent
  tag movement/deletion. Enable immutable GitHub Releases where available,
  attaching intended assets to the draft before publishing.
- No PAT or custom secret is needed: the workflow authenticates with the
  automatic `GITHUB_TOKEN`.
- Use a public repository for GitHub artifact attestations on non-Enterprise
  plans. Verify any organization restrictions on publishing and attestations.
- The existing GHCR package must be public and linked to this repository with
  Actions publishing access. Promotion uses anonymous registry reads to
  distinguish absent references (HTTP 404) from other registry errors. A
  private or unreadable package fails closed, rather than permitting tag
  replacement. For a new public package, make it public after the initial
  candidate push and before promoting release aliases.

## Release procedure

1. Merge changes to `main` and review successful CI and security results for
   the release revision, including unfixed vulnerabilities. Verify the real
   ORDS/APEX upload policy separately. See [deployment](deployment.md).
   Complete the [APEX component release checks](#apex-components) before publishing.
2. Explicitly tag the validated remote default-branch commit, not a feature
   branch or the pre-squash commit. The following example assumes a clean
   checkout and uses a placeholder version; replace it with a new SemVer
   version that has not been used before.

   ```bash
   git fetch origin --tags
   MAIN_SHA=$(git rev-parse origin/main)
   git log -1 --oneline "$MAIN_SHA"
   # Stop until full CI (CI required) and security checks pass for MAIN_SHA.
   RELEASE_TAG=vX.Y.Z
   git ls-remote --tags origin "refs/tags/$RELEASE_TAG"
   # Stop if the tag already exists; also check for an existing GitHub Release.
   git tag -a "$RELEASE_TAG" "$MAIN_SHA" -m "Release $RELEASE_TAG"
   git merge-base --is-ancestor "$RELEASE_TAG^{commit}" origin/main
   git push origin "refs/tags/$RELEASE_TAG"
   ```

   Create a draft GitHub Release for that existing tag, prepare release notes,
   attach the plug-in SQL and any other intended assets from that revision, and
   publish it. Mark the newest stable release as Latest.
3. Monitor the release preflight (stable tag, exact commit, default-branch
   ancestry and successful full CI on that commit), then the APEX validation
   job and both native build jobs
   (`ubuntu-26.04` and `ubuntu-26.04-arm`). Each builds once with Buildx,
   applies the final OCI labels before testing, verifies the architecture and
   label values, tests the local candidate, removes the disposable deployment
   and scans the exact tested local image using the same checksum-verified Trivy
   installer and scan script as the security workflow. It generates a CycloneDX
   SBOM and complete vulnerability report, and blocks fixable HIGH/CRITICAL findings.
   The scanner records and checks the local image ID before promotion; scanner,
   database or report errors also block publication.
   See [container security scanning](testing.md#container-security-scanning).
   The preflight requires the latest applicable push or manual CI run on the
   default branch, including its successful `CI required` job. A successful
   PR build is insufficient. If a partial workflow rerun does not include that
   required job in its current attempt, rerun all CI jobs and wait for success.
4. Each successful job checks its tested local image ID, pushes that exact
   candidate, verifies the registry platform manifest against the ID (the
   identity check accepts config or manifest IDs), requires OCI manifest media
   types, and attests the digest (provenance and SBOM). The publish job requires
   both successful jobs, creates a candidate OCI index from their exact digests
   with the final metadata annotations, verifies the two Linux platform
   descriptors and annotation values, attests the index, then promotes that
   digest without rebuilding.
   Each release tag is checked against the index digest. If either platform
   fails its gate, no release tags are promoted.
5. Review `release-reports-amd64` and `release-reports-arm64` (30-day retention)
   and the job summary. Each platform artifact contains its SBOM, all-severity
   vulnerability JSON, fixable HIGH/CRITICAL report, local image ID, verified
   image labels and available integration diagnostics. Verify anonymous pulls,
   the index and both platform digests and attestations. Scheduled and manual security runs
   also scan the actual published latest image by immutable digest.

A GitHub Release can be visible before the image is ready; monitor the job and
only announce image availability after publication succeeds. The exact version
and commit tags are fixed by project policy: `X.Y.Z`, `vX.Y.Z` and
`sha-<full commit SHA>`. All fixed tags are checked before named promotion.
Existing references with the same digest are idempotent; if any fixed tag
points to a different digest, promotion fails. Registry authentication,
rate-limit and server failures are not treated as missing tags. Never move or
reuse an already published release tag or rebuild to replace a published
digest. Use a fresh release version and a distinct reviewed commit instead.
For reproducible deployments, use the digest. The rolling tags are updated only if
GitHub identifies the release as Latest; publish stable releases in increasing
version order. Publication is serialized, but GitHub concurrency may replace a
pending run; check all releases before announcing them. Registry tag updates
are not atomic across all tags. Do not grant unrelated workflows or maintainers
unnecessary package write access. Failed promotion can leave partial tags;
inspect existing digests and attestations before recovery. Resume only by a
reviewed procedure using the same verified index digest, never by rebuilding
and overwriting fixed references. Candidate tags may remain after failures or
success. Retain the published
index, its child manifests and their attestations; remove obsolete candidate
references only with care, because deleting a package version may also delete
release tags sharing that digest or child manifests needed by a release.

## Release notes and verification record

Use the same structure for each stable release:

- **Overview:** reason for the release and its scope.
- **Changes:** features, fixes, security, development and documentation as
  applicable. Call out changed defaults or removed behavior.
- **Compatibility and migration:** scanner platforms, Compose/configuration
  implications, APEX/ORDS requirements, independent plug-in version and any
  unresolved limitations.
- **Container image:** expected fixed and rolling aliases, supported platforms,
  and instructions for digest and attestation verification. Describe images
  as expected until the publication workflow actually succeeds.
- **Assets:** importable APEX plug-in SQL and optional test-application archive
  when included; identify the source revision and tested component versions.
- **Validation:** tests actually performed, remaining limitations and the
  link to the [deployment acceptance checklist](verification.md).
- **Full changelog:** compare the previous successful release tag with the new
  one on GitHub (use the actual tags).

Prepare all intended assets and notes before publishing an immutable release.
After the publishing workflow succeeds, retain its verified index and child
digests, attestations and scan evidence; if release notes cannot be edited,
record this separately in an appropriate verification record. Never imply
that image publication or live application acceptance occurred merely because
a GitHub Release is visible. Follow the [security policy](../SECURITY.md)
and [maintenance guidance](maintenance.md) for findings and retention.

## APEX components

Before publishing a stable release:

1. Run the APEX regression and export consistency suite from the repository
   root (see [testing](testing.md#oracle-apex-tests)). The release workflow also
   runs this suite once, before both native container builds.
2. Review the standalone plug-in SQL, source files and the plug-in copy in the
   APEXlang export. The plug-in has an independent version; increment it when
   appropriate for plug-in changes, not for every container release. Re-export
   changed components natively as described in the [plug-in guide](../apex/plugin/README.md).
3. Validate the APEXlang application and perform live showcase and diagnostic
   acceptance tests in a development workspace using the
   [test application guide](../apex/test-app/README.md). Record tested APEX and
   ORDS versions and relevant results in the release notes.
4. From the tested release revision, manually attach the importable SQL file
   [`dynamic_action_plugin_fi_jaris_icap_upload_error_handler.sql`](../apex/plugin/dist/dynamic_action_plugin_fi_jaris_icap_upload_error_handler.sql)
   to the GitHub Release. This is the standalone plug-in installation asset.
   Optionally attach a separate `icap-upload-test.zip` containing the complete
   APEXlang application, including hidden metadata files. To create it from the
   intended release tag (replace `vX.Y.Z`):

   ```bash
   git archive --format=zip --prefix=icap-upload-test/ \
     --output=icap-upload-test.zip vX.Y.Z:apex/test-app/icap-upload-test
   ```

   The automatically generated project source archives already include both
   APEX components and their documentation. Link to the test application guide
   in the release notes if providing the separate application archive.

The workflow publishes container images only; APEX assets are attached manually
and do not have the container image attestations. A visible release or a
successful JavaScript test run does not establish live deployment readiness.

## OCI metadata

Each platform image configuration contains these standard
`org.opencontainers.image.*` labels:

| Suffix | Value |
| --- | --- |
| `title` | ClamAV ICAP for Oracle ORDS |
| `description` | Purpose of the scanner |
| `source`, `url` | GitHub repository URL |
| `version` | Stable release version without the leading v |
| `revision` | Full validated release commit SHA |

The optional `licenses` field is omitted; see the [project and container licensing](../README.md#license).
The OCI index contains matching annotations. The workflow explicitly requests
OCI media types with `--output type=docker,oci-mediatypes=true` when loading
each tested candidate locally. Releases require that the runner image store
preserve OCI platform manifests; Docker manifest lists cannot carry these OCI
index annotations. A mismatch fails closed before promotion. If a candidate
push returns a Docker manifest instead, inspect the runner's Buildx and
Docker image-store configuration before attempting another release; do not
remove the manifest check or recreate a previously published fixed tag.
The index is assembled with its annotations before provenance attestation:
changing annotations later would change its digest.

## Image tags and verification

A stable release publishes fixed `X.Y.Z`, `vX.Y.Z` and `sha-<full commit SHA>`. If it is the
Latest release on GitHub, it also updates `X.Y`, `X` and `latest`. Each tag
points to the same multi-platform index, so no architecture suffix is needed.

```bash
docker pull --platform linux/amd64 ghcr.io/jariolaine/clamav-icap:latest
docker pull --platform linux/arm64 ghcr.io/jariolaine/clamav-icap:latest
docker buildx imagetools inspect ghcr.io/jariolaine/clamav-icap:latest
```

Use the digest shown in the release workflow summary (replace `DIGEST` with the
actual `sha256:...` value):

```bash
DIGEST=sha256:REPLACE_WITH_RELEASE_DIGEST
gh attestation verify "oci://ghcr.io/jariolaine/clamav-icap@$DIGEST" \
  --repo jariolaine/clamav-icap
```

Inspect the published index metadata and its AMD64 child image's labels
using immutable digests:

```bash
IMAGE=ghcr.io/jariolaine/clamav-icap
docker buildx imagetools inspect --raw "$IMAGE@$DIGEST" | jq '{mediaType, annotations, manifests}'
AMD64_DIGEST=$(docker buildx imagetools inspect --raw "$IMAGE@$DIGEST" | \
  jq -er '.manifests[] | select(.platform.os == "linux" and .platform.architecture == "amd64") | .digest')
docker pull --platform linux/amd64 "$IMAGE@$AMD64_DIGEST"
docker image inspect "$IMAGE@$AMD64_DIGEST" --format '{{json .Config.Labels}}' | jq
```

The index attestation covers assembly of the tested images. Verify each child
manifest digest (shown by `imagetools inspect`) with the same command; for each
platform, also verify its SBOM attestation with
`--predicate-type https://cyclonedx.org/bom`. Review both SBOM reports and
attestations in GitHub as well. A valid attestation
establishes provenance, not freedom from vulnerabilities or proof of fail-closed
ORDS behavior. The default Ubuntu base tag is mutable; review package versions
and consider pinning the base-image digest as part of release preparation.
Buildx uses the runner's local cache; no cross-run cache or external Docker
publishing action is required.

References: [GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry),
[artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations).
