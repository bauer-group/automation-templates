#!/usr/bin/env bash
#
# Regression test for the tool installs of ../action.yml.
#
# pip was installed with `curl get-pip.py | python3 --user`: python3 has no --user
# option, so on a runner with python3 but without pip3 the step ended with
# "unknown option --user" and the action never checked a license. Syft and FOSSA were
# installed by piping a script of the vendor's main branch into a shell. Pinned:
#
#   - pip comes from `python3 -m ensurepip`; where Python cannot do that (as in
#     Debian and Ubuntu) a warning names the package to install and the step goes on;
#   - with pip3 present, pip is not touched;
#   - Python dependencies whose licenses could not be read, because pip3 or pip-licenses
#     is missing, make the status "warning" and are named in the summary. "pass" and "All
#     licenses are compliant" would claim a check that did not take place;
#   - Syft and FOSSA are installed from the GitHub release and only with a matching
#     checksum. Without one the check goes on without Syft, while a FOSSA analysis
#     that was asked for with an API key fails the step instead of being skipped.
#
# The steps' real bodies run on a PATH that holds nothing but stubs and the basic
# tools they need, so what the runner has installed does not matter.
#
# Needs bash, coreutils, awk, tar and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/actions/license-compliance/tests/install-tools.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ACTION_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I - "$ACTION_DIR/action.yml" "$WORK" <<'PYEOF' || exit 1
import sys, yaml
with open(sys.argv[1], encoding="utf-8") as fh:
    steps = yaml.safe_load(fh)["runs"]["steps"]
for key, name in (("tools", "Install License Scanning Tools"), ("fossa", "FOSSA Integration"),
                  ("dependencies", "📦 Scan Dependencies"), ("verdict", "✅ Compliance Check")):
    found = [s for s in steps if name in s["name"]]
    if len(found) != 1 or "${{" in found[0]["run"]:
        sys.exit(f"FATAL: step '{name}' is missing or interpolates an expression into its script")
    with open(f"{sys.argv[2]}/{key}.sh", "w", encoding="utf-8", newline="\n") as out:
        out.write(found[0]["run"])
PYEOF

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); sed 's/^/         /' "$STATE/out"; }
check() { if [ "$2" = "$3" ]; then pass "$1"; else fail "$1 (expected '$3', got '$2')"; fi; }
says() { if grep -q -- "$2" "$STATE/out"; then pass "$1"; else fail "$1"; fi; }

# --- PATH: the basic tools and stubs ----------------------------------------------
mkdir -p "$WORK/bin" "$WORK/fixture"
for tool in bash sh cat grep sed awk tr cut head tail tee sort xargs echo mkdir mktemp rm cp mv ln chmod install tar gzip sha256sum; do
  ln -s "$(type -P "$tool")" "$WORK/bin/$tool"
done
for tool in syft fossa; do
  printf '#!/bin/sh\necho "%s $*" >> "$STATE/calls"\n' "$tool" > "$WORK/fixture/$tool"
  chmod +x "$WORK/fixture/$tool"
done
tar -czf "$WORK/archive" -C "$WORK/fixture" syft fossa
GOOD_SUM="$(sha256sum "$WORK/archive" | cut -d' ' -f1)"
export FIXTURE="$WORK/archive" GOOD_SUM

# python3: rejects options it does not have, as the real one does. ensurepip creates
# pip3 in the user's bin directory when $ENSUREPIP is "works".
cat > "$WORK/bin/python3" <<'STUB'
#!/usr/bin/env bash
echo "python3 $*" >> "$STATE/calls"
case "$*" in
  "-m ensurepip"*)
    [ "$ENSUREPIP" = works ] || { echo "python3: No module named ensurepip" >&2; exit 1; }
    mkdir -p "$HOME/.local/bin"
    printf '#!/bin/sh\necho "pip3 $*" >> "$STATE/calls"\n' > "$HOME/.local/bin/pip3"
    chmod +x "$HOME/.local/bin/pip3" ;;
  *)
    echo "unknown option $1" >&2
    exit 2 ;;
esac
STUB
cat > "$WORK/bin/curl" <<'STUB'
#!/usr/bin/env bash
out="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift ;;
    -w | -H | --connect-timeout | --max-time) shift ;;
    -*) ;;
    *) url="$1" ;;
  esac
  shift
done
echo "curl $url" >> "$STATE/calls"
case "$url" in
  https://github.com/*/releases/latest) printf '%s' "${url%latest}tag/v9.9.9" ;;
  https://github.com/*_checksums.txt | https://github.com/*.sha256)
    sum="$GOOD_SUM"
    [ "${SUM:-good}" = good ] || sum="$(printf '0%.0s' {1..64})"
    printf '%s  %s\n' "$sum" "$(cat "$STATE/archive-name")" > "$out" ;;
  https://github.com/*.tar.gz)
    echo "${url##*/}" > "$STATE/archive-name"
    cp "$FIXTURE" "$out" ;;
  *) echo "curl: (22) The requested URL returned error: 404" >&2; exit 22 ;;
esac
STUB
printf '#!/bin/sh\ncase "$1" in -m) echo x86_64 ;; *) echo Linux ;; esac\n' > "$WORK/bin/uname"
printf '#!/bin/sh\n:\n' > "$WORK/bin/sleep"
printf '#!/bin/sh\n"$@"\n' > "$WORK/bin/sudo"
chmod +x "$WORK/bin/python3" "$WORK/bin/curl" "$WORK/bin/uname" "$WORK/bin/sleep" "$WORK/bin/sudo"

# run_step <tools|fossa>: env passed through by the caller. $PIP3=yes puts a pip3 on PATH.
CASE=0
run_step() {
  CASE=$((CASE + 1))
  export STATE="$WORK/state.$CASE"
  mkdir -p "$STATE/home" "$STATE/bin" "$STATE/license-reports"
  : > "$STATE/calls"
  : > "$STATE/path"
  if [ "${PIP3:-no}" = yes ]; then
    printf '#!/bin/sh\necho "pip3 $*" >> "$STATE/calls"\n' > "$STATE/bin/pip3"
    chmod +x "$STATE/bin/pip3"
  fi
  (cd "$STATE" && HOME="$STATE/home" GITHUB_PATH="$STATE/path" GITHUB_ACTION_PATH="$ACTION_DIR" FOSSA_API_KEY=not-a-key \
    ENSUREPIP="${ENSUREPIP:-works}" PATH="$STATE/bin:$WORK/bin" \
    "$WORK/bin/bash" --noprofile --norc -eo pipefail "$WORK/$1.sh") > "$STATE/out" 2>&1
  RC=$?
}
calls() { grep -c -- "$1" "$STATE/calls"; }

# run_verdict: the dependency scan and the compliance check that reads its outputs, in the
# directory of the last run_step. $PIP_LICENSES is what pip-licenses prints.
run_verdict() {
  : > "$STATE/outputs"
  if [ -n "${PIP_LICENSES:-}" ]; then
    printf '#!/bin/sh\necho "%s"\n' "$PIP_LICENSES" > "$STATE/bin/pip-licenses"
    chmod +x "$STATE/bin/pip-licenses"
  fi
  output() { sed -n "s/^$1=//p" "$STATE/outputs"; }
  (
    cd "$STATE" || exit 99
    [ -z "${MANIFEST:-}" ] || : > "$MANIFEST"
    export HOME="$STATE/home" GITHUB_OUTPUT="$STATE/outputs" PATH="$STATE/bin:$WORK/bin" \
      INPUT_FORBIDDEN_LICENSES=GPL-3.0 INPUT_ALLOWED_LICENSES=MIT
    "$WORK/bin/bash" --noprofile --norc -eo pipefail "$WORK/dependencies.sh" || exit 1
    SCAN_FORBIDDEN_FOUND=false SCAN_UNKNOWN_FOUND="${UNKNOWN:-false}" SCAN_DEP_FORBIDDEN_FOUND="$(output dep-forbidden-found)" \
      SCAN_PYTHON_UNCHECKED="$(output python-unchecked)" SCAN_FORBIDDEN_COUNT=0 SCAN_UNKNOWN_COUNT=0 SCAN_SBOM_GENERATED=false \
      FOSSA_KEY_SET=false "$WORK/bin/bash" --noprofile --norc -eo pipefail "$WORK/verdict.sh"
  ) > "$STATE/out" 2>&1
  RC=$?
  VERDICT="$RC $(output compliance-status) $(output license-summary)"
}

echo "- pip"
ENSUREPIP=works run_step tools
check "without pip3 it comes from ensurepip, and is used" \
  "$RC $(calls '^python3 -m ensurepip --user$') $(calls '^pip3 install --user')" "0 1 1"
ENSUREPIP=missing run_step tools
check "without ensurepip the step goes on" "$RC $(calls '^pip3 ')" "0 0"
says "and a warning names the package to install" '^::warning::.*python3-pip'
check "Syft is still installed" "$([ -x "$STATE/home/.local/bin/syft" ] && echo yes)" yes
PIP3=yes run_step tools
check "an existing pip3 is used as it is" "$RC $(calls '^python3 ') $(calls '^pip3 install --user')" "0 0 1"

echo "- Python dependency licenses"
for manifest in requirements.txt pyproject.toml; do
  ENSUREPIP=missing run_step tools
  MANIFEST="$manifest" run_verdict
  check "$manifest without pip3: a warning, not a pass" "$VERDICT" "0 warning ⚠️ Python dependency licenses not checked"
  says "and an annotation says so" '^::warning title=Python dependency licenses not checked::'
done
PIP3=yes run_step tools
MANIFEST=requirements.txt run_verdict
check "pip-licenses does not run: a warning, not a pass" "$VERDICT" "0 warning ⚠️ Python dependency licenses not checked"
MANIFEST=requirements.txt UNKNOWN=true run_verdict
check "together with an unknown license: both are named" "$VERDICT" \
  "0 warning ⚠️ Unknown licenses found - review required; Python dependency licenses not checked"
PIP3=yes run_step tools
MANIFEST=requirements.txt PIP_LICENSES='| lib | 1.0 | MIT |' run_verdict
check "allowed licenses in the report: a pass" "$VERDICT" "0 pass ✅ All licenses are compliant"
MANIFEST=requirements.txt PIP_LICENSES='| lib | 1.0 | GPL-3.0 |' run_verdict
check "a forbidden license in the report: a fail" "$VERDICT" "0 fail ❌ Forbidden licenses detected"
ENSUREPIP=missing run_step tools
MANIFEST='' run_verdict
check "no Python dependencies, no pip3: a pass" "$VERDICT" "0 pass ✅ All licenses are compliant"

echo "- Syft"
PIP3=yes run_step tools
check "installed from its release and on the PATH of the next steps" \
  "$([ -x "$STATE/home/.local/bin/syft" ] && echo yes) $(grep -cx "$STATE/home/.local/bin" "$STATE/path" | sed 's/[1-9]/yes/')" "yes yes"
check "nothing is requested outside the release" "$(calls '^curl ') $(calls '^curl https://github.com/anchore/syft/releases/')" "3 3"
SUM=bad PIP3=yes run_step tools
check "a wrong checksum: not installed, the step goes on" "$RC $([ -e "$STATE/home/.local/bin/syft" ] || echo no)" "0 no"
says "and says so" '^::error::Checksum mismatch for syft_'

echo "- FOSSA"
run_step fossa
check "installed from its release and run" "$RC $(calls '^fossa analyze')" "0 1"
check "nothing is requested outside the release" "$(calls '^curl ') $(calls '^curl https://github.com/fossas/fossa-cli/releases/')" "3 3"
SUM=bad run_step fossa
check "a wrong checksum: not run, the step fails" "$RC $(calls '^fossa ')" "1 0"
says "and says so" '^::error::Checksum mismatch for fossa_'

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
