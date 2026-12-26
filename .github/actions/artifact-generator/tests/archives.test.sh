#!/usr/bin/env bash
#
# Behavioural test for the archive steps of ../action.yml.
#
# exclude-paths was pasted unquoted into both commands:
#   - tar got the first path as a file to archive (`tar ... .git --exclude=...`), so
#     it was included, or the step failed when it did not exist;
#   - for zip the shell replaced dist/* with the entries of dist, and files deeper in
#     it were archived anyway;
#   - tar was given *, which leaves out .dockerignore and every other dotfile.
# Split at spaces too, "my dir" excluded an unrelated "dir" instead, and ./dist was
# excluded from the zip only.
# A Windows binary directory was zipped to ../artifacts, which exists only next to a
# directory at the top level.
#
# Runs the real steps, extracted from action.yml at runtime, and lists the archives.
#
# Usage: bash .github/actions/artifact-generator/tests/archives.test.sh

set -uo pipefail

ACTION="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/action.yml"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

for tool in zip unzip tar; do
  command -v "$tool" >/dev/null 2>&1 || { echo "FATAL: $tool is required to run this test"; exit 1; }
done

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

# extract_run <step name> <file>
extract_run() {
  awk -v name="    - name: $1" '
    { sub(/\r$/, "") }
    $0 == name { found = 1; next }
    found && !body && $0 == "      run: |" { body = 1; next }
    body && /^ {0,7}[^ ]/ { exit }
    body { sub(/^        /, ""); print }
  ' "$ACTION" > "$2"
  if [ ! -s "$2" ]; then echo "FATAL: action.yml has no step '$1' - it was renamed; update this test."; exit 1; fi
}
extract_run "🗂️ Generate Source Archives" "$WORK/source.sh"
extract_run "📦 Package Binary Archives" "$WORK/binary.sh"

DEFAULT_EXCLUDES=$(sed -n '/^  exclude-paths:$/,/default:/s/^    default: '\''\(.*\)'\''.*/\1/p' "$ACTION")

# run_step <script> [NAME=value ...]: STATUS, and the archives in $WORK/repo/artifacts
run_step() {
  local script="$1"
  shift
  rm -rf "$WORK/repo"
  mkdir -p "$WORK/repo"/{artifacts,.git,.github/workflows,.github/config,node_modules/dep/lib,dist/js/deep,src/app,out/bin/windows-amd64}
  [ -z "${SPACES:-}" ] || mkdir -p "$WORK/repo/my dir" "$WORK/repo/dir"
  (
    cd "$WORK/repo" || exit 99
    touch .git/config .github/workflows/ci.yml .github/config/a.json .dockerignore README.md \
      node_modules/dep/lib/index.js dist/app.js dist/js/deep/chunk.js src/app/main.c out/bin/windows-amd64/app.exe
    [ -z "${SPACES:-}" ] || touch "my dir/file" dir/file
    env GITHUB_REPOSITORY=acme/tool GITHUB_OUTPUT="$WORK/output" INPUT_VERSION=1.0.0 INPUT_SOURCE_FORMATS=zip,tar.gz "$@" \
      bash --noprofile --norc -eo pipefail "$script"
  ) > "$WORK/log" 2>&1
  STATUS=$?
}
files() { grep -v '/$' | LC_ALL=C sort | tr '\n' ' '; }
in_zip() { unzip -Z1 "$WORK/repo/artifacts/$1" 2>/dev/null | files; }
in_tar() { tar -tzf "$WORK/repo/artifacts/tool-1.0.0-source.tar.gz" 2>/dev/null | files; }

REST=".dockerignore .github/config/a.json README.md out/bin/windows-amd64/app.exe src/app/main.c "

# <label>|<exclude-paths>|<files expected in both archives>
while IFS='|' read -r label excludes expected; do
  run_step "$WORK/source.sh" INPUT_EXCLUDE_PATHS="$excludes"
  check "$label: succeeds" "$STATUS" 0
  check "$label: zip" "$(in_zip tool-1.0.0-source.zip)" "$expected"
  check "$label: tar.gz" "$(in_tar)" "$expected"
done <<EOF
the default paths|$DEFAULT_EXCLUDES|$REST
the first path exists|dist,node_modules,.github/workflows|$REST
the first path does not exist|vendor,dist,node_modules,.github/workflows|$REST
spaces, a trailing slash and a single file|dist/, node_modules, .github, README.md|.dockerignore out/bin/windows-amd64/app.exe src/app/main.c 
nothing excluded||.dockerignore .github/config/a.json .github/workflows/ci.yml README.md dist/app.js dist/js/deep/chunk.js node_modules/dep/lib/index.js out/bin/windows-amd64/app.exe src/app/main.c 
EOF

SPACES=1 run_step "$WORK/source.sh" INPUT_EXCLUDE_PATHS='my dir, ./dist, ./node_modules/ ,.github/workflows'
check "a path with a space and leading ./: succeeds" "$STATUS" 0
check "a path with a space and leading ./: zip" "$(in_zip tool-1.0.0-source.zip)" ".dockerignore .github/config/a.json README.md dir/file out/bin/windows-amd64/app.exe src/app/main.c "
check "a path with a space and leading ./: tar.gz" "$(in_tar)" ".dockerignore .github/config/a.json README.md dir/file out/bin/windows-amd64/app.exe src/app/main.c "

run_step "$WORK/binary.sh" INPUT_BINARY_PATHS=out/bin/windows-amd64
check "a nested Windows binary directory is zipped" "$STATUS $(in_zip tool-1.0.0-windows-amd64.zip)" "0 app.exe "

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
