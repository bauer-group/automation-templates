#!/usr/bin/env bash
#
# Regression test for ../install-tool.sh and its wiring.
#
# Two incidents and a weakness led to it. A release went red on "curl: (35) Recv
# failure: Connection reset by peer" while installing Syft, after the image had
# been pushed, so its SBOM was lost (issue #101). get.trivy.dev, from which Trivy's
# install.sh takes its tarball, stopped resolving on 2026-11-03 and every image
# scan failed (issue #136). And the vendor scripts were piped into a shell from
# their main branch, partly with an unverified download as the fallback. Pinned:
#
#   - every tool is requested under the asset and checksum names its vendor
#     publishes, from github.com releases only;
#   - "latest" is resolved from the /releases/latest redirect, an explicit version
#     skips that lookup, and something that is no version is requested nowhere;
#   - an archive is installed only when its digest matches the checksums file, and
#     a mismatch or a missing entry is neither installed nor retried;
#   - a connection reset on any of the downloads is retried; a persistent failure
#     gives up after a bounded number of attempts with an error naming the tool,
#     and the backoff grows and is not slept after the last attempt;
#   - every scanner install in docker-build, fork-docker-build, gitleaks-scan and
#     trufflehog-scan takes this way, and no `curl | sh` is left in the templates.
#
# `curl`, `uname` and `sleep` are stubbed on PATH: nothing is downloaded, nothing
# is waited. The archives are real ones, holding a stand-in binary.
#
# Needs bash, tar, sha256sum and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/actions/docker-build/tests/install-tool.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ACTIONS="$(cd "$SCRIPT_DIR/../.." && pwd)"
HELPER="$ACTIONS/docker-build/install-tool.sh"
ACTION_FILE="$ACTIONS/docker-build/action.yml"
FORK_WORKFLOW="$ACTIONS/../workflows/fork-docker-build.yml"

for f in "$HELPER" "$ACTION_FILE" "$FORK_WORKFLOW"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: $(basename "$f") not found at $f"
    exit 1
  fi
done
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# --- Stubs ------------------------------------------------------------------------
#
# curl answers the latest-release redirect, any archive (one tarball holding a
# stand-in for every tool) and any checksums file (listing the archive last
# requested, next to an unrelated entry). It fails with exit 35 for the first
# $FAILS calls. $SUM is "good", "bad" or "none" (no entry for the archive).
mkdir -p "$WORK/bin" "$WORK/fixture"
for tool in trivy syft grype gitleaks trufflehog fossa; do
  printf '#!/bin/sh\necho "%s 9.9.9"\n' "$tool" > "$WORK/fixture/$tool"
  chmod +x "$WORK/fixture/$tool"
done
tar -czf "$WORK/archive" -C "$WORK/fixture" trivy syft grype gitleaks trufflehog fossa
GOOD_SUM="$(sha256sum "$WORK/archive" | cut -d' ' -f1)"
export FIXTURE="$WORK/archive" GOOD_SUM

cat > "$WORK/bin/curl" <<'STUB'
#!/usr/bin/env bash
out="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift ;;
    -w | --connect-timeout | --max-time) shift ;;
    -*) ;;
    *) url="$1" ;;
  esac
  shift
done
echo "$url" >> "$STATE/urls"
if [ "$(wc -l < "$STATE/urls")" -le "${FAILS:-0}" ]; then
  echo "curl: (35) Recv failure: Connection reset by peer" >&2
  exit 35
fi
case "$url" in
  https://github.com/*/releases/latest)
    printf '%s' "${url%latest}tag/v9.9.9" ;;
  https://github.com/*_checksums.txt | https://github.com/*.sha256)
    name="$(cat "$STATE/archive-name")"
    # FOSSA marks the name as binary ("*name"), the others do not.
    case "$url" in *.sha256) mark=" *" ;; *) mark="  " ;; esac
    case "${SUM:-good}" in
      good) sum="$GOOD_SUM" ;;
      bad) sum="$(printf '0%.0s' {1..64})" ;;
      none) sum="$GOOD_SUM" name="other-$name" ;;
    esac
    printf '%s  unrelated_9.9.9_linux_amd64.tar.gz\n%s%s%s\n' "$(printf '1%.0s' {1..64})" "$sum" "$mark" "$name" > "$out" ;;
  https://github.com/*.tar.gz | https://github.com/*.zip)
    echo "${url##*/}" > "$STATE/archive-name"
    cp "$FIXTURE" "$out" ;;
  *)
    echo "curl: (6) Could not resolve host" >&2
    exit 6 ;;
esac
STUB
cat > "$WORK/bin/uname" <<'STUB'
#!/usr/bin/env bash
case "${1:-}" in -m) echo "${FAKE_ARCH:-x86_64}" ;; *) echo "${FAKE_OS:-Linux}" ;; esac
STUB
cat > "$WORK/bin/sleep" <<'STUB'
#!/usr/bin/env bash
echo "$1" >> "$STATE/sleeps"
STUB
chmod +x "$WORK/bin/"*

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); }
check() { if [ "$2" = "$3" ]; then pass "$1"; else fail "$1 (expected '$3', got '$2')"; fi; }
says() { if grep -q -- "$2" "$STATE/out"; then pass "$1"; else fail "$1"; sed 's/^/         /' "$STATE/out"; fi; }

CASE=0
new_state() {
  CASE=$((CASE + 1))
  export STATE="$WORK/state.$CASE"
  mkdir -p "$STATE"
  : > "$STATE/urls"
}
# run_case <tool> [version]: fresh state, env passed through by the caller.
run_case() {
  new_state
  PATH="$WORK/bin:$PATH" bash "$HELPER" "$1" "$STATE/new/bindir" "${@:2}" > "$STATE/out" 2>&1
  RC=$?
  INSTALLED=$([ -x "$STATE/new/bindir/$1" ] && echo yes || echo no)
  REQUESTS=$(grep -c . "$STATE/urls")
  SLEEPS=$(tr '\n' ' ' 2>/dev/null < "$STATE/sleeps" | sed 's/ $//')
  WARNINGS=$(grep -c '^::warning::' "$STATE/out")
}

echo "- asset and checksum names"
# Checked against the releases of 2026-12: trivy 0.77.0, syft 1.58.0, grype
# 0.124.0, gitleaks 8.30.1, trufflehog 3.101.0, fossa 3.24.1.
names() {  # names <tool> <uname -s> <uname -m> <archive> <checksums> <repository>
  FAKE_OS="$2" FAKE_ARCH="$3" run_case "$1" 9.9.9
  check "$1 on $2 $3" "$RC $INSTALLED $(tr '\n' ' ' < "$STATE/urls")" \
    "0 yes https://github.com/$6/releases/download/v9.9.9/$4 https://github.com/$6/releases/download/v9.9.9/$5 "
}
names trivy Linux x86_64 trivy_9.9.9_Linux-64bit.tar.gz trivy_9.9.9_checksums.txt aquasecurity/trivy
names trivy Linux aarch64 trivy_9.9.9_Linux-ARM64.tar.gz trivy_9.9.9_checksums.txt aquasecurity/trivy
names trivy Darwin arm64 trivy_9.9.9_macOS-ARM64.tar.gz trivy_9.9.9_checksums.txt aquasecurity/trivy
names syft Linux x86_64 syft_9.9.9_linux_amd64.tar.gz syft_9.9.9_checksums.txt anchore/syft
names grype Linux aarch64 grype_9.9.9_linux_arm64.tar.gz grype_9.9.9_checksums.txt anchore/grype
names gitleaks Linux x86_64 gitleaks_9.9.9_linux_x64.tar.gz gitleaks_9.9.9_checksums.txt gitleaks/gitleaks
names gitleaks Darwin arm64 gitleaks_9.9.9_darwin_arm64.tar.gz gitleaks_9.9.9_checksums.txt gitleaks/gitleaks
names trufflehog Linux x86_64 trufflehog_9.9.9_linux_amd64.tar.gz trufflehog_9.9.9_checksums.txt trufflesecurity/trufflehog
names fossa Linux x86_64 fossa_9.9.9_linux_amd64.tar.gz fossa_9.9.9_linux_amd64.tar.gz.sha256 fossas/fossa-cli
names fossa Darwin arm64 fossa_9.9.9_darwin_arm64.zip fossa_9.9.9_darwin_arm64.zip.sha256 fossas/fossa-cli
FAKE_ARCH=riscv64 run_case syft
check "an architecture without an asset fails before any request" "$RC $REQUESTS" "1 0"

echo "- version"
for version in "" latest; do
  run_case trivy "$version"
  check "'$version' is resolved from the redirect" "$RC $(head -n1 "$STATE/urls") $REQUESTS" \
    "0 https://github.com/aquasecurity/trivy/releases/latest 3"
done
run_case trivy v0.76.2
check "a v-prefix is accepted, no latest lookup" "$RC $(head -n1 "$STATE/urls") $REQUESTS" \
  "0 https://github.com/aquasecurity/trivy/releases/download/v0.76.2/trivy_0.76.2_Linux-64bit.tar.gz 2"
for version in main 8 "../../../o/r/releases/download/v1.0.0/x" "1.2.3 x" $'1.2.3\n1.2.4'; do
  run_case gitleaks "$version"
  check "$(printf '%q' "$version") is no version: nothing is requested" "$RC $REQUESTS $INSTALLED" "2 0 no"
done

echo "- checksum"
for sum in bad none; do
  SUM=$sum run_case trufflehog
  check "$sum: not installed, not retried" "$RC $INSTALLED $REQUESTS '$SLEEPS'" "1 no 3 ''"
  says "$sum: the error names the archive" '^::error::Checksum mismatch for trufflehog_9.9.9_linux_amd64.tar.gz'
done

echo "- connection resets"
# The calls are: latest lookup, archive, checksums, then the same again.
FAILS=2 run_case syft
check "recovers" "$RC $INSTALLED $WARNINGS" "0 yes 2"
check "backoff grows: 10 s, then 20 s" "$SLEEPS" "10 20"

echo "- persistent failure"
FAILS=99 run_case syft
check "gives up after three attempts" "$RC $INSTALLED $REQUESTS" "1 no 3"
check "no sleep after the last attempt" "$SLEEPS" "10 20"
says "error names the tool and the attempts" '^::error::Installing Syft failed after 3 attempts'

echo "- usage"
run_case syft ""
check "an empty version is the latest" "$RC $INSTALLED" "0 yes"
new_state
PATH="$WORK/bin:$PATH" bash "$HELPER" syft > /dev/null 2>&1
check "missing bindir is a usage error" "$?" 2
run_case https://example.invalid/install.sh
check "a tool it does not know is a usage error" "$RC $REQUESTS" "2 0"

echo "wiring"

# The real install step of an action, run the way the runner does: the action's own
# directory in GITHUB_ACTION_PATH, install-tool.sh found from there.
action_step() {  # action_step <action> <part of the step name> <tool>, plus the step's env
  new_state
  mkdir -p "$STATE/home"
  : > "$STATE/path"
  python3 -I - "$ACTIONS/$1/action.yml" "$2" > "$STATE/step.sh" <<'PYEOF'
import sys, yaml
with open(sys.argv[1], encoding="utf-8") as fh:
    steps = [s for s in yaml.safe_load(fh)["runs"]["steps"] if sys.argv[2] in s["name"]]
if len(steps) != 1 or "${{" in steps[0]["run"]:
    sys.exit("FATAL: step missing or interpolates an expression into its script")
sys.stdout.buffer.write(steps[0]["run"].encode())
PYEOF
  (cd "$STATE" && PATH="$WORK/bin:$PATH" HOME="$STATE/home" GITHUB_PATH="$STATE/path" GITHUB_ACTION_PATH="$ACTIONS/$1" \
    bash --noprofile --norc -eo pipefail "$STATE/step.sh") > "$STATE/out" 2>&1
  RC=$?
  INSTALLED=$([ -x "$STATE/home/.local/bin/$3" ] && echo yes || echo no)
  ON_PATH=$(grep -c "^$STATE/home/.local/bin\$" "$STATE/path")
}
for case in "gitleaks-scan|Install Gitleaks|gitleaks" "trufflehog-scan|Install TruffleHog|trufflehog"; do
  IFS='|' read -r action step tool <<< "$case"
  export INPUT_GITLEAKS_VERSION=latest INPUT_TRUFFLEHOG_VERSION=3.95.8 INPUT_GITHUB_TOKEN=""
  action_step "$action" "$step" "$tool"
  check "$action: installed and on the PATH of the next steps" "$RC $INSTALLED $ON_PATH" "0 yes 1"
  SUM=bad action_step "$action" "$step" "$tool"
  check "$action: a wrong checksum fails the step" "$RC $INSTALLED" "1 no"
done

for tool in trivy grype syft; do
  if grep -qE "bash \"\\\$GITHUB_ACTION_PATH/install-tool.sh\" $tool /usr/local/bin" "$ACTION_FILE"; then
    pass "docker-build installs $tool through install-tool.sh"
  else
    fail "docker-build installs $tool through install-tool.sh"
  fi
done

# The security step fails closed: an install that gave up must not leave
# scan-passed unset, because downstream reads an unset output as an empty string.
if [ "$(grep -A1 'install-tool.sh" \(trivy\|grype\)' "$ACTION_FILE" | grep -c 'scan-passed=false')" -eq 2 ]; then
  pass "a failed scanner install sets scan-passed=false"
else
  fail "a failed scanner install sets scan-passed=false"
fi

if grep -q 'for attempt in 1 2 3; do' "$FORK_WORKFLOW" \
   && grep -q 'Installing Trivy failed after 3 attempts' "$FORK_WORKFLOW"; then
  pass "fork-docker-build retries the Trivy install and stops on failure"
else
  fail "fork-docker-build retries the Trivy install and stops on failure"
fi

# Command lines only: comments may name what is no longer done.
FOUND="$(grep -rnE --include='*.yml' --include='*.sh' --exclude-dir=tests \
  '(curl|wget) .*\| *(sudo +)?(ba)?sh( |$)|get\.trivy\.dev|raw\.githubusercontent\.com.*/install[^ ]*\.sh' \
  "$ACTIONS" "$ACTIONS/../workflows")"
SEARCHED=$?  # 1 = no match, above that the search itself failed
FOUND="$(grep -vE '^[^:]+:[0-9]+:[[:space:]]*#' <<< "$FOUND")"
if [ "$SEARCHED" -le 1 ] && [ -z "$FOUND" ]; then
  pass "no action or workflow pipes a download into a shell"
else
  fail "no action or workflow pipes a download into a shell"
  echo "$FOUND"
fi

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
