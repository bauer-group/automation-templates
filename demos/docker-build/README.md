# Docker Build Demo

A small image for [`docker-build.yml`](../../.github/workflows/docker-build.yml).
[`demo-docker-build.yml`](../../.github/workflows/demo-docker-build.yml) builds it for `linux/amd64` and `linux/arm64`, pushes
it to GHCR, and looks at the published image from outside:

| Check | How |
| --- | --- |
| The build has only the latest commit | `git rev-parse --is-shallow-repository` in the build job |
| The image is an index with both platforms, and each has a provenance | `docker buildx imagetools inspect` |
| The provenance names the build arguments | The value of `DEMO_VERSION` is in it |
| The SBOM is signed for exactly this image, by `docker-build.yml` | `gh attestation verify` |
| The same check rejects a digest without a signature | `gh attestation verify` with the digest of one platform |
| The image starts and has the version of the workflow | `docker run` |

`docker-build.yml` takes its actions from `@main`. A change of an action is therefore tested by the run after the merge, not
by the one on its branch.

Each run publishes a package of its own and deletes it at the end. The signature cannot be taken back: for a public repository
it is in the public log of Sigstore. That is why this demo runs only when the template or the demo changes, and not every week.

## Look at Your Own Image

```bash
IMAGE=ghcr.io/<owner>/<image>:<tag>
docker buildx imagetools inspect "$IMAGE"                                   # platforms and provenance entries
docker buildx imagetools inspect "$IMAGE" --format '{{json .Provenance}}'   # how it was built
gh attestation verify "oci://$IMAGE" --repo <owner>/<repo> \
  --predicate-type https://cyclonedx.org/bom \
  --signer-workflow bauer-group/automation-templates/.github/workflows/docker-build.yml
```
