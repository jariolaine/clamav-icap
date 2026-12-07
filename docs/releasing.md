# Publishing container images

[Back to README](../README.md)

Official images are published to `ghcr.io/jariolaine/clamav-icap` by the
`Publish container image` workflow when a stable GitHub Release is published.
A tag push alone does not publish an image. Pre-releases are skipped. The
published platform is Linux AMD64; add ARM64 only after validating it with the
same integration, operations and vulnerability gates.

## Repository and package settings

- Enable GitHub Actions and allow the pinned actions used by the workflows.
- Keep repository default workflow permissions read-only. The release job
  requests `packages: write`, `id-token: write`, `attestations: write` and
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
3. Monitor the release workflow. It builds once with Buildx, tests the local
   candidate, removes the disposable deployment, generates a CycloneDX SBOM
   and complete vulnerability report, and blocks fixable high/critical issues.
4. After those gates pass, it pushes the candidate under a run-specific tag,
   signs build provenance and SBOM attestations for the registry digest, and
   promotes that digest to release tags without rebuilding. Each promoted tag
   is checked against the expected digest. A failed gate does not promote tags.
5. Review the release-reports artifact (30-day retention) and job summary. After
   making the package public, verify a pull without authentication and verify
   the image digest and attestations.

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
manifest and its attestations; remove obsolete candidate references only with
care, because deleting a package version may also delete release tags sharing
that digest.

## Image tags and verification

A stable release publishes `X.Y.Z` and `sha-<full commit SHA>`. If it is the
Latest release on GitHub, it also updates `X.Y`, `X` and `latest`.

```bash
docker pull ghcr.io/jariolaine/clamav-icap:latest
docker buildx imagetools inspect ghcr.io/jariolaine/clamav-icap:latest
```

Use the digest shown in the release workflow summary (replace `DIGEST` with the
actual `sha256:...` value):

```bash
DIGEST=sha256:REPLACE_WITH_RELEASE_DIGEST
gh attestation verify "oci://ghcr.io/jariolaine/clamav-icap@$DIGEST" \
  --repo jariolaine/clamav-icap
```

Review the SBOM report and attestations in GitHub as well. A valid attestation
establishes provenance, not freedom from vulnerabilities or proof of fail-closed
ORDS behavior. The default Ubuntu base tag is mutable; review package versions
and consider pinning the base-image digest as part of release preparation.
Buildx uses the runner's local cache; no cross-run cache or external Docker
publishing action is required.

References: [GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry),
[artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations).
