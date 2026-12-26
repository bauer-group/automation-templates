#!/usr/bin/env bash
#
# Regression test for the actionlint install step of ../modules-validate-workflows.yml.
#
# The step piped the release tarball straight from curl into tar and into
# /usr/local/bin, without comparing it with anything. This runs the step's real
# body and pins:
#
#   - a tarball whose sha256 matches the pinned one is installed, with no lookup
#     of the release's checksums file; a different one fails the step;
#   - a version without a pin is verified against the checksums file of its own
#     release, with a notice; a mismatch, an entry that is missing and a file
#     that is missing all fail;
#   - a malformed version is rejected before anything is requested;
#   - a failed download is retried a bounded number of times;
#   - the default version has a pin, and this repository's own validation run
#     passes no version, so it always tests the default callers get.
#
# `curl`, `sudo` and `sleep` are stubbed on PATH: nothing is downloaded or
# installed. The tarball is a real one, holding a stand-in `actionlint`.
#
# Needs bash, sha256sum and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/validate-workflows-install.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); }
check() { if [ "$2" = "$3" ]; then pass "$1"; else fail "$1 (expected '$3', got '$2')"; fi; }

# --- The real step body, the default version and the pinned checksums -----------
python3 -I - "$SCRIPT_DIR/.." "$WORK" <<'PYEOF' || exit 1
import re, sys, yaml
workflows, work = sys.argv[1:3]
def load(name):
    with open(f"{workflows}/{name}", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
def save(name, text):
    with open(f"{work}/{name}", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
module = load("modules-validate-workflows.yml")
steps = [s for s in module["jobs"]["validate"]["steps"] if "Install actionlint" in s["name"]]
if len(steps) != 1 or "${{" in steps[0]["run"]:
    sys.exit("FATAL: the install step is missing or interpolates an expression into its script")
save("step.sh", steps[0]["run"])
save("default", module[True]["workflow_call"]["inputs"]["actionlint-version"]["default"])
save("pins", "".join(f"{v} {s}\n" for v, s in re.findall(r"^\s*([0-9.]+)\) EXPECTED=([0-9a-f]{64}) ;;$", steps[0]["run"], re.M)))
save("override", str("actionlint-version" in load("workflow-validation.yml")["jobs"]["validate"]["with"]))
PYEOF
DEFAULT="$(cat "$WORK/default")"
PIN="$(awk -v v="$DEFAULT" '$1 == v { print $2 }' "$WORK/pins")"

# --- Fixture --------------------------------------------------------------------
mkdir -p "$WORK/fixture" "$WORK/bin"
printf '#!/bin/sh\necho stand-in\n' > "$WORK/fixture/actionlint"
chmod +x "$WORK/fixture/actionlint"
tar -czf "$WORK/actionlint.tar.gz" -C "$WORK/fixture" actionlint
GOOD="$(sha256sum "$WORK/actionlint.tar.gz" | cut -d' ' -f1)"
BAD="$(printf '0%.0s' {1..64})"
# The pinned digest cannot be produced by a stand-in, so for the pinned case the
# script gets the digest of the fixture in its place; nothing else is changed.
sed "s/$PIN/$GOOD/" "$WORK/step.sh" > "$WORK/step-fixture-pin.sh"

cat > "$WORK/bin/curl" <<'EOF'
#!/usr/bin/env bash
out="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift ;;
    --connect-timeout | --max-time) shift ;;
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
  *_linux_amd64.tar.gz) cp "$FIXTURE" "$out" ;;
  *_checksums.txt)
    [ "$SUMS" != 404 ] || { echo "curl: (22) The requested URL returned error: 404" >&2; exit 22; }
    printf '%s\n' "$SUMS" > "$out" ;;
  *) exit 6 ;;
esac
EOF
cat > "$WORK/bin/sudo" <<'EOF'
#!/usr/bin/env bash
# The step only moves the binary to /usr/local/bin; take it to the case's directory.
[ "$#" -eq 3 ] && [ "$1 $3" = "mv /usr/local/bin/" ] || { echo "unexpected: sudo $*" >&2; exit 99; }
mv "$2" "$STATE/bin/"
EOF
printf '#!/bin/sh\n:\n' > "$WORK/bin/sleep"
chmod +x "$WORK/bin/"*
export FIXTURE="$WORK/actionlint.tar.gz"

# run_case <script> <version> <checksums file content or 404>
CASE=0
run_case() {
  CASE=$((CASE + 1))
  export STATE="$WORK/state.$CASE"
  mkdir -p "$STATE/bin"
  : > "$STATE/urls"
  (cd "$STATE" && SUMS="$3" ACTIONLINT_VERSION="$2" PATH="$STATE/bin:$WORK/bin:$PATH" \
    bash --noprofile --norc -eo pipefail "$WORK/$1") > "$STATE/out" 2>&1
  RC=$?
  REQUESTS=$(grep -c . "$STATE/urls")
  INSTALLED=$([ -x "$STATE/bin/actionlint" ] && echo yes || echo no)
}
says() { if grep -q -- "$2" "$STATE/out"; then pass "$1"; else fail "$1"; sed 's/^/         /' "$STATE/out"; fi; }

echo "- the default"
check "the default version $DEFAULT has a pinned checksum" "${#PIN}" 64
check "workflow-validation.yml passes no actionlint-version" "$(cat "$WORK/override")" False

echo "- pinned version, right checksum"
run_case step-fixture-pin.sh "$DEFAULT" 404
check "exit code" "$RC" 0
check "actionlint installed" "$INSTALLED" yes
check "only the tarball is requested" "$(cat "$STATE/urls")" \
  "https://github.com/rhysd/actionlint/releases/download/v$DEFAULT/actionlint_${DEFAULT}_linux_amd64.tar.gz"

echo "- pinned version, other content"
run_case step.sh "$DEFAULT" "$GOOD  actionlint_${DEFAULT}_linux_amd64.tar.gz"
check "exit code" "$RC" 1
check "nothing installed" "$INSTALLED" no
check "the release's own checksums do not override the pin" "$REQUESTS" 1
says "the error names the tarball" "^::error .*Checksum mismatch for actionlint_${DEFAULT}_linux_amd64.tar.gz"

echo "- unknown version"
run_case step.sh 9.9.9 "$BAD  actionlint_9.9.9_linux_arm64.tar.gz
$GOOD  actionlint_9.9.9_linux_amd64.tar.gz"
check "exit code" "$RC" 0
check "actionlint installed" "$INSTALLED" yes
says "a notice says it is weaker than a pin" "^::notice .*weaker than a pin"

echo "- unknown version, wrong checksum"
run_case step.sh 9.9.9 "$BAD  actionlint_9.9.9_linux_amd64.tar.gz"
check "exit code" "$RC" 1
check "nothing installed" "$INSTALLED" no

echo "- unknown version, not in the checksums file"
run_case step.sh 9.9.9 "$GOOD  actionlint_9.9.9_linux_arm64.tar.gz"
check "exit code" "$RC" 1
check "nothing installed" "$INSTALLED" no
says "the error says so" "^::error .*has no checksum for"

echo "- unknown version, no checksums file"
run_case step.sh 9.9.9 404
check "exit code" "$RC" 1
check "nothing installed" "$INSTALLED" no

echo "- malformed versions"
for version in "" latest v1.7.12 1.7 1.7.12-rc1 "1.7.12/../../x" $'1.7.12\n1.7.7' "1.7.12 "; do
  run_case step.sh "$version" 404
  check "$(printf '%q' "$version"): rejected before any request" "$RC $REQUESTS $INSTALLED" "1 0 no"
done

echo "- transient download failure"
FAILS=2 run_case step-fixture-pin.sh "$DEFAULT" 404
check "installed on the third attempt" "$RC $REQUESTS $INSTALLED" "0 3 yes"

echo "- persistent download failure"
FAILS=99 run_case step-fixture-pin.sh "$DEFAULT" 404
check "fails after three attempts" "$RC $REQUESTS $INSTALLED" "1 3 no"

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
