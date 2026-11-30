#!/usr/bin/env bash
#
# Test for ../push.sh and the shape of ../action.yml (NuGet.org Trusted Publishing).
#
# LIB-Shared-NET stopped publishing to nuget.org on 2026-11-16: every push used
# the NUGET_API_KEY secret, which had expired, and the template's
# "trusted-publishing" branch only passed a placeholder key. Real Trusted
# Publishing cannot run inside the reusable workflow (nuget.org matches the
# policy against job_workflow_ref of the package repository), so the push moved
# into this composite action, which runs in the caller's job. This pins:
#
#   - every .nupkg is pushed with the key from NuGet/login, *.symbols.nupkg never;
#   - .snupkg files are pushed explicitly (a rerun recovers missing symbols),
#     never through dotnet's pairing, and a symbol failure only warns;
#   - --skip-duplicate and push-symbols follow their switches;
#   - the artifact name, download path and login id agree across the files;
#   - one failing package does not stop the others, but fails the step;
#   - no key, no directory or no package fails with an error, never silently;
#   - action.yml gets the key from NuGet/login and hands it over via env only.
#
# `dotnet` is stubbed on PATH: nothing is pushed.
#
# Usage: bash .github/actions/nuget-trusted-publish/tests/push.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PUSH="$SCRIPT_DIR/../push.sh"
ACTION="$SCRIPT_DIR/../action.yml"
[ -f "$PUSH" ] || { echo "FATAL: push.sh not found at $PUSH"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

mkdir -p "$WORK/bin"
cat > "$WORK/bin/dotnet" <<'STUB'
#!/usr/bin/env bash
echo "$*" >> "$CALLS"
case "$3" in *Broken*) exit 1 ;; esac
exit 0
STUB
chmod +x "$WORK/bin/dotnet"

# run_case <name> [VAR=value ...]: fresh package dir with three packages, then push.sh
run_case() {
  CASE="$WORK/$1"; shift
  mkdir -p "$CASE/pkgs/sub"
  : > "$CASE/pkgs/Acme.Core.1.0.0.nupkg"
  : > "$CASE/pkgs/Acme.Core.1.0.0.snupkg"
  : > "$CASE/pkgs/Acme.Core.1.0.0.symbols.nupkg"
  : > "$CASE/pkgs/sub/Acme.Data.1.0.0.nupkg"
  export CALLS="$CASE/calls" GITHUB_OUTPUT="$CASE/output" GITHUB_STEP_SUMMARY="$CASE/summary"
  : > "$CALLS"; : > "$GITHUB_OUTPUT"
  env PATH="$WORK/bin:$PATH" NUGET_API_KEY="short-lived-key" PACKAGE_DIR="$CASE/pkgs" "$@" \
    bash "$PUSH" > "$CASE/out" 2>&1
  RC=$?
}

echo "- defaults"
run_case defaults
check "succeeds" "$RC" 0
check "pushes both .nupkg files" "$(grep -c '\.nupkg ' "$CALLS")" 2
check "never pushes *.symbols.nupkg" "$(grep -c 'symbols.nupkg' "$CALLS")" 0
check ".nupkg pushes never pair symbols implicitly" "$(grep '\.nupkg ' "$CALLS" | grep -c -- '--no-symbols')" 2
check "pushes the .snupkg explicitly" "$(grep -c 'Acme.Core.1.0.0.snupkg ' "$CALLS")" 1
check "uses the key from NuGet/login" "$(grep -c -- '--api-key short-lived-key' "$CALLS")" 3
check "targets nuget.org" "$(grep -c -- '--source https://api.nuget.org/v3/index.json' "$CALLS")" 3
check "skips duplicates by default" "$(grep -c -- '--skip-duplicate' "$CALLS")" 3
check "masks the key" "$(grep -c '^::add-mask::short-lived-key$' "$CASE/out")" 1
check "reports the count" "$(cat "$GITHUB_OUTPUT")" "pushed-count=2"

echo "- switches off"
run_case switches SKIP_DUPLICATE=false PUSH_SYMBOLS=false
check "no --skip-duplicate" "$(grep -c -- '--skip-duplicate' "$CALLS")" 0
check "no symbol push" "$(grep -c '\.snupkg' "$CALLS")" 0

echo "- symbol push fails"
run_case symfail
: > "$CASE/pkgs/Acme.Broken.Sym.1.0.0.snupkg"
: > "$CALLS"; : > "$GITHUB_OUTPUT"
env PATH="$WORK/bin:$PATH" NUGET_API_KEY="short-lived-key" PACKAGE_DIR="$CASE/pkgs" bash "$PUSH" > "$CASE/out" 2>&1
RC=$?
check "does not fail the step (packages are live)" "$RC" 0
check "warns about the missing symbols" "$(grep -c '^::warning title=Symbols not published::Acme.Broken.Sym.1.0.0.snupkg' "$CASE/out")" 1
check "still pushes the other symbol package" "$(grep -c 'Acme.Core.1.0.0.snupkg ' "$CALLS")" 1

echo "- one package fails"
run_case partial
: > "$CASE/pkgs/Acme.Broken.1.0.0.nupkg"
: > "$CALLS"; : > "$GITHUB_OUTPUT"
env PATH="$WORK/bin:$PATH" NUGET_API_KEY="short-lived-key" PACKAGE_DIR="$CASE/pkgs" bash "$PUSH" > "$CASE/out" 2>&1
RC=$?
check "fails the step" "$RC" 1
check "still pushes the other packages" "$(grep -c '\.nupkg ' "$CALLS")" 3
check "names the failed package" "$(grep -c '^::error title=Push failed::Acme.Broken.1.0.0.nupkg' "$CASE/out")" 1
check "counts only the successful pushes" "$(cat "$GITHUB_OUTPUT")" "pushed-count=2"

echo "- no key from NuGet/login"
run_case nokey NUGET_API_KEY=
check "fails" "$RC" 1
check "explains the policy/user/permission causes" "$(grep -c '^::error title=No API key from NuGet/login::' "$CASE/out")" 1
check "pushes nothing" "$(grep -c '^nuget push ' "$CALLS")" 0

echo "- empty artifact"
CASE="$WORK/empty"; mkdir -p "$CASE/pkgs"; export CALLS="$CASE/calls"; : > "$CALLS"
env PATH="$WORK/bin:$PATH" NUGET_API_KEY="k" PACKAGE_DIR="$CASE/pkgs" GITHUB_OUTPUT=/dev/null bash "$PUSH" > "$CASE/out" 2>&1
check "fails without packages" "$?" 1
check "says so" "$(grep -c '^::error title=No packages::' "$CASE/out")" 1

echo "- missing directory"
env PATH="$WORK/bin:$PATH" NUGET_API_KEY="k" PACKAGE_DIR="$WORK/does-not-exist" bash "$PUSH" > "$WORK/nodir.out" 2>&1
check "fails" "$?" 1

echo "- contract between action.yml, push.sh and dotnet-publish-library.yml"
TEMPLATE="$SCRIPT_DIR/../../../workflows/dotnet-publish-library.yml"
UPLOADER="$SCRIPT_DIR/../../dotnet-nuget/action.yml"
# The artifact-name output must equal what dotnet-nuget uploads - a name mismatch
# is how LIB-Shared-NET 4.0.3 once published the 4.0.2-pr.310 packages.
# shellcheck disable=SC2016 # literal workflow expressions
check "artifact-name output is nuget-packages + the build's artifact-suffix" \
  "$(grep -cF 'value: nuget-packages${{ jobs.build.outputs.artifact-suffix }}' "$TEMPLATE")" 1
# shellcheck disable=SC2016
check "the build job exports the suffix it passes to dotnet-nuget" \
  "$(grep -cF 'artifact-suffix: ${{ steps.artifact.outputs.suffix }}' "$TEMPLATE")" 2
# shellcheck disable=SC2016
check "dotnet-nuget uploads nuget-packages + artifact-suffix" \
  "$(grep -cF 'name: nuget-packages${{ inputs.artifact-suffix }}' "$UPLOADER")" 1
check "download path and PACKAGE_DIR are the same directory" \
  "$(grep -cE 'runner\.temp \}\}/nuget-trusted-publish$' "$ACTION")" 2
check "the login step id matches the key reference" "$(grep -cE '^      id: login$' "$ACTION")" 1
check "no placeholder 'az' key is left in the template" "$(grep -c -- '--api-key az' "$TEMPLATE")" 0
check "no placeholder 'az' key is left in dotnet-nuget" "$(grep -c -- '--api-key az' "$UPLOADER")" 0
check "the template no longer requests id-token" "$(grep -cE '^  id-token: write' "$TEMPLATE")" 0

echo "- action.yml"
check "logs in with NuGet/login" "$(grep -c 'uses: NuGet/login@v1' "$ACTION")" 1
check "hands the key over via env" "$(grep -c 'NUGET_API_KEY: \${{ steps.login.outputs.NUGET_API_KEY }}' "$ACTION")" 1
check "never puts the key into a run line" "$(grep -E '^\s+run:' "$ACTION" | grep -c 'NUGET_API_KEY')" 0
check "runs push.sh from the action directory" "$(grep -c 'run: bash "\$GITHUB_ACTION_PATH/push.sh"' "$ACTION")" 1

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
