#!/usr/bin/env bash
#
# Pushes every package in PACKAGE_DIR to nuget.org with NUGET_API_KEY - the
# short-lived key from NuGet/login. Used by action.yml in this directory.
#
# Environment:
#   NUGET_API_KEY   required, the key returned by NuGet/login
#   PACKAGE_DIR     required, directory searched recursively for *.nupkg
#   NUGET_SOURCE    optional, default https://api.nuget.org/v3/index.json
#   SKIP_DUPLICATE  'true' (default) treats an existing version as success
#   PUSH_SYMBOLS    'true' (default) also pushes every .snupkg
#
# Every package is attempted even after a failure; the script fails if any
# .nupkg failed, so a partial publish is never reported green. Symbol packages
# are pushed explicitly, not through dotnet's automatic pairing: dotnet pushes
# the paired .snupkg only when the .nupkg itself was pushed, so with
# --skip-duplicate a rerun would never recover symbols that failed the first
# time. A symbol failure is a warning - the packages are already live.

set -euo pipefail

if [ -z "${NUGET_API_KEY:-}" ]; then
  echo "::error title=No API key from NuGet/login::NuGet/login returned no key. Check that the nuget.org policy lists this repository and this workflow file, that nuget-user is the profile name of the policy's creator, and that the job has permissions id-token: write."
  exit 1
fi
echo "::add-mask::$NUGET_API_KEY"

if [ -z "${PACKAGE_DIR:-}" ] || [ ! -d "$PACKAGE_DIR" ]; then
  echo "::error title=No package directory::PACKAGE_DIR '${PACKAGE_DIR:-}' does not exist."
  exit 1
fi

ARGS=(--source "${NUGET_SOURCE:-https://api.nuget.org/v3/index.json}" --api-key "$NUGET_API_KEY")
if [ "${SKIP_DUPLICATE:-true}" = "true" ]; then ARGS+=(--skip-duplicate); fi

PACKAGES=()
while IFS= read -r f; do PACKAGES+=("$f"); done < <(
  find "$PACKAGE_DIR" -type f -name '*.nupkg' ! -name '*.symbols.nupkg' | LC_ALL=C sort
)
if [ "${#PACKAGES[@]}" -eq 0 ]; then
  echo "::error title=No packages::No .nupkg file in $PACKAGE_DIR - was the artifact built with create-package: true?"
  exit 1
fi

PUSHED=0
FAILED=()
for pkg in "${PACKAGES[@]}"; do
  name="$(basename "$pkg")"
  echo "Pushing $name"
  if dotnet nuget push "$pkg" "${ARGS[@]}" --no-symbols; then
    PUSHED=$((PUSHED + 1))
  else
    FAILED+=("$name")
    echo "::error title=Push failed::$name was not published to nuget.org"
  fi
done

SYMBOLS_FAILED=()
if [ "${PUSH_SYMBOLS:-true}" = "true" ]; then
  while IFS= read -r sym; do
    [ -n "$sym" ] || continue
    name="$(basename "$sym")"
    echo "Pushing symbols $name"
    if ! dotnet nuget push "$sym" "${ARGS[@]}"; then
      SYMBOLS_FAILED+=("$name")
      echo "::warning title=Symbols not published::$name - rerun the job to retry (published versions are skipped)"
    fi
  done < <(find "$PACKAGE_DIR" -type f -name '*.snupkg' | LC_ALL=C sort)
fi

echo "pushed-count=$PUSHED" >> "${GITHUB_OUTPUT:-/dev/null}"
{
  echo "### 📦 nuget.org (Trusted Publishing)"
  echo ""
  echo "Pushed: $PUSHED of ${#PACKAGES[@]}"
  for name in "${FAILED[@]+"${FAILED[@]}"}"; do echo "- ❌ $name"; done
  for name in "${SYMBOLS_FAILED[@]+"${SYMBOLS_FAILED[@]}"}"; do echo "- ⚠️ symbols: $name"; done
} >> "${GITHUB_STEP_SUMMARY:-/dev/null}"

if [ "${#FAILED[@]}" -gt 0 ]; then
  echo "${#FAILED[@]} of ${#PACKAGES[@]} package(s) failed to push."
  exit 1
fi
echo "All ${#PACKAGES[@]} package(s) pushed."
