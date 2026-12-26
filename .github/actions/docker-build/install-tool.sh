#!/usr/bin/env bash
#
# Installs a scanner from its GitHub release and verifies the archive against the
# checksums file of the same release. Used by docker-build and by the actions
# gitleaks-scan, trufflehog-scan and license-compliance next to it, which call it
# as "$GITHUB_ACTION_PATH/../docker-build/install-tool.sh".
#
# The vendors' own `curl .../main/install.sh | sh` ran whatever their main branch
# held at that moment, and Trivy's fetched the archive from get.trivy.dev: when
# that host stopped resolving on 2026-11-03, every image scan failed and releases
# were tagged without an image (issue #136). The GitHub release carries the
# archive and the checksums, so nothing else has to be reachable or trusted.
#
# The whole install is retried, not only one of its downloads (issue #101: a
# release lost its SBOM to a single "Connection reset by peer"). curl's own
# --retry does not cover a reset without --retry-all-errors, which needs curl
# >= 7.71 - not a given on an older self-hosted runner. A checksum mismatch is
# not retried: a complete download with the wrong digest is not a network hiccup.
#
# Usage: install-tool.sh <tool> <bindir> [version]
#   tool:    trivy, syft, grype, gitleaks, trufflehog or fossa
#   version: vX.Y.Z or X.Y.Z; empty or "latest" = the latest release
# Env:   INSTALL_ATTEMPTS (default 3)
#        INSTALL_BACKOFF  (seconds, default 10; attempt n waits n * INSTALL_BACKOFF)

set -uo pipefail

TOOL="${1:-}"
BINDIR="${2:-}"
VERSION="${3:-}"
ATTEMPTS="${INSTALL_ATTEMPTS:-3}"
BACKOFF="${INSTALL_BACKOFF:-10}"

if [ -z "$TOOL" ] || [ -z "$BINDIR" ]; then
  echo "::error::usage: install-tool.sh <tool> <bindir> [version]"
  exit 2
fi

case "$(uname -s)" in
  Linux) OS=linux ;;
  Darwin) OS=darwin ;;
  *) echo "::error::Installing $TOOL: no release asset for OS $(uname -s)"; exit 1 ;;
esac
case "$(uname -m)" in
  x86_64 | amd64) ARCH=amd64 ;;
  aarch64 | arm64) ARCH=arm64 ;;
  *) echo "::error::Installing $TOOL: no release asset for architecture $(uname -m)"; exit 1 ;;
esac

# Asset names as each vendor publishes them: <tool>_<version>_<PLATFORM>.<EXT>.
PLATFORM="${OS}_${ARCH}"
EXT=tar.gz
case "$TOOL" in
  trivy)
    NAME=Trivy REPO=aquasecurity/trivy
    case "$OS" in darwin) PLATFORM=macOS ;; *) PLATFORM=Linux ;; esac
    case "$ARCH" in arm64) PLATFORM="$PLATFORM-ARM64" ;; *) PLATFORM="$PLATFORM-64bit" ;; esac
    ;;
  syft) NAME=Syft REPO=anchore/syft ;;
  grype) NAME=Grype REPO=anchore/grype ;;
  gitleaks) NAME=Gitleaks REPO=gitleaks/gitleaks PLATFORM="${PLATFORM/amd64/x64}" ;;
  trufflehog) NAME=TruffleHog REPO=trufflesecurity/trufflehog ;;
  # macOS gets a zip only; the tar there (bsdtar) unpacks it like a tarball.
  fossa) NAME=FOSSA REPO=fossas/fossa-cli; [ "$OS" != darwin ] || EXT=zip ;;
  *) echo "::error::install-tool.sh does not know '$TOOL' (trivy, syft, grype, gitleaks, trufflehog, fossa)"; exit 2 ;;
esac
RELEASES="https://github.com/$REPO/releases"

VERSION="${VERSION#v}"
[ "$VERSION" != latest ] || VERSION=""
if [ -n "$VERSION" ] && ! [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+.][0-9A-Za-z.-]+)?$ ]]; then
  echo "::error::Installing $NAME: '$VERSION' is not a version like 1.2.3"
  exit 2
fi

mkdir -p "$BINDIR"
if [ ! -w "$BINDIR" ]; then
  echo "::error::Installing $NAME: $BINDIR is not writable"
  exit 1
fi

sha256() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# Returns 0 on success, 1 for a retryable failure, 3 for a checksum mismatch.
install_once() {
  local version="$VERSION" url archive checksums want got
  if [ -z "$version" ]; then
    # /releases/latest redirects to /releases/tag/<tag>: no API call, no token,
    # no API rate limit.
    url="$(curl -sSfL --connect-timeout 10 --max-time 30 -o /dev/null -w '%{url_effective}' "$RELEASES/latest")" || return 1
    version="${url##*/}"
    version="${version#v}"
  fi
  archive="${TOOL}_${version}_${PLATFORM}.${EXT}"
  checksums="${TOOL}_${version}_checksums.txt"
  [ "$TOOL" != fossa ] || checksums="$archive.sha256"

  echo "$NAME v$version ($PLATFORM) from $RELEASES/download/v$version"
  curl -sSfL --connect-timeout 10 --max-time 180 -o "$WORK/$archive" "$RELEASES/download/v$version/$archive" || return 1
  curl -sSfL --connect-timeout 10 --max-time 60 -o "$WORK/$checksums" "$RELEASES/download/v$version/$checksums" || return 1

  want="$(awk -v f="$archive" '$2 == f || $2 == "*" f {print $1}' "$WORK/$checksums")"
  got="$(sha256 "$WORK/$archive")"
  if [ -z "$want" ] || [ "$want" != "$got" ]; then
    echo "::error::Checksum mismatch for $archive: release lists '${want:-nothing}', download is '$got'. Not installed."
    return 3
  fi

  tar -xzf "$WORK/$archive" -C "$WORK" "$TOOL" || return 1
  install -m 0755 "$WORK/$TOOL" "$BINDIR/$TOOL" || return 1
  echo "Installed $NAME v$version to $BINDIR"
}

for ((attempt = 1; attempt <= ATTEMPTS; attempt++)); do
  install_once
  rc=$?
  [ "$rc" -eq 0 ] && exit 0
  [ "$rc" -eq 3 ] && exit 1
  if [ "$attempt" -lt "$ATTEMPTS" ]; then
    echo "::warning::Installing $NAME failed (attempt $attempt of $ATTEMPTS) - retrying in $((attempt * BACKOFF)) s."
    sleep "$((attempt * BACKOFF))"
  fi
done

echo "::error::Installing $NAME failed after $ATTEMPTS attempts. The curl output above names the download that failed (github.com release assets). Re-running helps only if that was a transient network error."
exit 1
