# Publishing container images

[Back to README](../README.md)

Official images are published to `ghcr.io/jariolaine/clamav-icap` by the
`Publish container image` workflow when a stable GitHub Release is published.
A tag push alone does not publish an image. Pre-releases are skipped. The
release workflow publishes a shared Linux AMD64/ARM64 image index. Both
platforms must pass the same integration, operations and vulnerability gates.

## Repository and package settings

- Enable GitHub Actions and allow the pinned actions used by the workflows.
- Keep repository default workflow permissions read-only. The architecture-specific release jobs and final publishing job
  request `packages: write`, `id-token: write`, `attestations: write` and
  `artifact-metadata: write` in addition to `contents: read`.
- No PAT or custom secret is needed: the workflow authenticates with the
  automatic `GITHUB_TOKEN`.
- Use a public repository for GitHub artifact attestations on non-Enterprise
  plans. Verify any organization restrictions on publishing and attestations.
- After the first successful publication, open the package settings and change
  visibility to Public. New GHCR packages are private by default. Check that the
  package is linked to this repository and grants its Actions workflows access.

## Release procedure

1. Merge changes to `main` and review successful CI and security results for
   the release revision, including unfixed vulnerabilities. Verify the real
   ORDS/APEX upload policy separately. See [deployment](deployment.md).
2. Create and publish a GitHub Release with a stable tag of the form `vX.Y.Z`
   targeting the tested commit. Use GitHub Releases for release notes. Mark the
   newest stable release as Latest.
3. Monitor both native build jobs (`ubuntu-26.04` and `ubuntu-26.04-arm`).
   Each builds once with Buildx, verifies the architecture, tests the local
   candidate, removes the disposable deployment, generates a CycloneDX SBOM
   and complete vulnerability report, and blocks fixable high/critical issues.
4. Each successful job pushes its own candidate and attests the platform digest
   (provenance and SBOM). The publish job requires both successful jobs, creates
   a candidate index from their exact digests, verifies the two Linux platform
   descriptors, attests the index, then promotes that digest without rebuilding.
   Each release tag is checked against the index digest. If either platform
   fails its gate, no release tags are promoted.
5. Review `release-reports-amd64` and `release-reports-arm64` (30-day retention)
   and the job summary. After making the package public, verify anonymous pulls,
   the index and both platform digests and attestations.

A GitHub Release can be visible before the image is ready; monitor the job and
only announce image availability after publication succeeds. The exact version
and commit tags are updated by successful reruns; they are not immutable. Avoid
rebuilding an already published version; issue a new release instead. For
reproducible deployments, use the digest. The rolling tags are updated only if
GitHub identifies the release as Latest; publish stable releases in increasing
version order. Publication is serialized, but GitHub concurrency may replace a
pending run; check all releases before announcing them. Registry tag updates
are not atomic across all tags. Failed promotion can leave partial tags, and
candidate tags may remain after failures or success. Retain the published
index, its child manifests and their attestations; remove obsolete candidate
references only with care, because deleting a package version may also delete
release tags sharing that digest or child manifests needed by a release.

## Image tags and verification

A stable release publishes `X.Y.Z` and `sha-<full commit SHA>`. If it is the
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
