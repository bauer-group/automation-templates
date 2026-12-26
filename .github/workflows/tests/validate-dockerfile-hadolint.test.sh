#!/usr/bin/env bash
#
# Regression test for the Hadolint install in ../modules-validate-dockerfile.yml.
#
# The binary was downloaded and run without comparing it with anything, and always as
# the x86_64 build, which an arm64 runner cannot execute. This runs the step's real
# body up to the point where Hadolint is ready and pins:
#
#   - x86_64 and arm64 get their own build, any other architecture an error;
#   - a binary is made executable only when its sha256 is the pinned one;
#   - a failed download is retried a bounded number of times;
#   - a hadolint that is already installed is used, and nothing is downloaded.
#
# `curl`, `uname` and `sleep` are stubbed on PATH: nothing is downloaded. The pinned
# digests were taken from the .sha256 files of the Hadolint release.
#
# Needs bash, sha256sum and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/validate-dockerfile-hadolint.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

python3 -I - "$SCRIPT_DIR/../modules-validate-dockerfile.yml" > "$WORK/step.sh" <<'PYEOF' || exit 1
import sys, yaml
with open(sys.argv[1], encoding="utf-8") as fh:
    jobs = yaml.safe_load(fh)["jobs"]
steps = [s for j in jobs.values() for s in j["steps"] if s.get("id") == "hadolint"]
end = "# Build hadolint arguments"
install, found, _ = steps[0]["run"].partition(end) if len(steps) == 1 else ("", "", "")
if not found or "${{" in install:
    sys.exit("FATAL: the Hadolint step changed its shape - update this test")
sys.stdout.buffer.write((install + 'echo "READY $HADOLINT_CMD"\n').encode())
PYEOF

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); sed 's/^/         /' "$STATE/out"; }
check() { if [ "$2" = "$3" ]; then pass "$1"; else fail "$1 (expected '$3', got '$2')"; fi; }

mkdir -p "$WORK/bin" "$WORK/installed"
printf '#!/bin/sh\necho stand-in\n' > "$WORK/fixture"
GOOD="$(sha256sum "$WORK/fixture" | cut -d' ' -f1)"
export FIXTURE="$WORK/fixture"
# A stand-in cannot have a pinned digest, so for the good case the script gets the
# digest of the stand-in in place of one pin; nothing else is changed.
pin_of() { sed -n "/HADOLINT_ASSET=\"$1\"/,/;;/s/.*HADOLINT_SHA256=\"\([0-9a-f]\{64\}\)\".*/\1/p" "$WORK/step.sh"; }

# Only the bash stubs are looked up here, so a hadolint on the machine stays unseen.
for tool in bash sha256sum chmod; do ln -s "$(command -v "$tool")" "$WORK/bin/$tool"; done
cat > "$WORK/bin/curl" <<'STUB'
#!/usr/bin/env bash
for arg in "$@"; do
  [ "${prev:-}" != -o ] || out="$arg"
  case "$arg" in https://*) echo "$arg" >> "$STATE/urls" ;; esac
  prev="$arg"
done
mapfile -t seen < "$STATE/urls"
[ "${#seen[@]}" -gt "${FAILS:-0}" ] || { echo "curl: (35) Recv failure: Connection reset by peer" >&2; exit 35; }
printf '%s\n' "$(< "$FIXTURE")" > "$out"
STUB
# The previous form of the step used wget; without a stub it could not even be told apart.
cat > "$WORK/bin/wget" <<'STUB'
#!/usr/bin/env bash
echo "${@: -1}" >> "$STATE/urls"
printf '%s\n' "$(< "$FIXTURE")" > "$2"
STUB
printf '#!/bin/sh\ncase "$1" in -m) echo "$FAKE_ARCH" ;; *) echo Linux ;; esac\n' > "$WORK/bin/uname"
printf '#!/bin/sh\n:\n' > "$WORK/bin/sleep"
cp "$WORK/fixture" "$WORK/installed/hadolint"
chmod +x "$WORK/bin/curl" "$WORK/bin/wget" "$WORK/bin/uname" "$WORK/bin/sleep" "$WORK/installed/hadolint"

# run_case <script> <uname -m> [extra PATH directory]
CASE=0
run_case() {
  CASE=$((CASE + 1))
  export STATE="$WORK/state.$CASE"
  mkdir -p "$STATE/tmp"
  : > "$STATE/urls"
  FAKE_ARCH="$2" RUNNER_TEMP="$STATE/tmp" PATH="${3:+$3:}$WORK/bin" \
    "$WORK/bin/bash" --noprofile --norc -eo pipefail "$WORK/$1" > "$STATE/out" 2>&1
  RC=$?
  READY="$(sed -n 's/^READY //p' "$STATE/out")"
  REQUESTS=$(grep -c . "$STATE/urls")
}
BASE=https://github.com/hadolint/hadolint/releases/download/v2.12.0

for case in "x86_64 hadolint-Linux-x86_64" "aarch64 hadolint-Linux-arm64"; do
  read -r arch asset <<< "$case"
  echo "- $arch"
  PIN="$(pin_of "$asset")"
  sed "s/${PIN:-no pin}/$GOOD/" "$WORK/step.sh" > "$WORK/step-fixture-pin.sh"
  run_case step-fixture-pin.sh "$arch"
  check "the matching build is downloaded" "$(cat "$STATE/urls")" "$BASE/$asset"
  check "and ready to run" "$RC $([ -x "$READY" ] && "$READY")" "0 stand-in"
  run_case step.sh "$arch"
  check "another digest than the pinned one fails the step" "$RC '$READY'" "1 ''"
  check "and leaves nothing executable" "$(find "$STATE/tmp" -type f -perm /111)" ""
done

echo "- other architectures"
run_case step.sh riscv64
check "fail before any request" "$RC $REQUESTS" "1 0"

echo "- download failures"
FAILS=2 run_case step-fixture-pin.sh aarch64
check "a reset is retried" "$RC $REQUESTS" "0 3"
FAILS=99 run_case step-fixture-pin.sh aarch64
check "three attempts at most" "$RC $REQUESTS '$READY'" "1 3 ''"

echo "- already installed"
run_case step.sh x86_64 "$WORK/installed"
check "used as it is" "$RC $REQUESTS $READY" "0 0 hadolint"

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
