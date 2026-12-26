#!/usr/bin/env bash
#
# Regression test for the free-space lookup before the Trivy scan, in ../action.yml
# and, as an inline copy, in fork-docker-build.yml.
#
# avail_bytes asks for /var/lib/docker first and for / when that prints nothing. On a
# runner without /var/lib/docker (rootless or remote Docker) it never got to /: the
# fallback awk read an empty input, failed on the field index -2, and under the
# runner's `bash -eo pipefail` that ended the step. Pinned: a missing path
# falls through to /, with GNU df and with one that only knows -P.
#
# Needs bash, awk, df and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/actions/docker-build/tests/scan-disk-space.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

# The function and its first use, from the real scan steps.
python3 -I - "$SCRIPT_DIR/../action.yml" "$SCRIPT_DIR/../../../workflows/fork-docker-build.yml" "$WORK" <<'PYEOF' || exit 1
import re, sys, yaml
def load(path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)
action, fork = load(sys.argv[1]), load(sys.argv[2])
steps = {"docker-build": action["runs"]["steps"],
         "fork-docker-build": [s for j in fork["jobs"].values() for s in j.get("steps", [])]}
for name, candidates in steps.items():
    blocks = [m for s in candidates for m in re.findall(
        r"^( *avail_bytes\(\) \{.*?AVAIL_BYTES=0)$", s.get("run", ""), re.S | re.M)]
    if len(blocks) != 1 or "/var/lib/docker" not in blocks[0]:
        sys.exit(f"FATAL: {name}: the free-space lookup changed its shape - update this test")
    with open(f"{sys.argv[3]}/{name}.sh", "w", encoding="utf-8", newline="\n") as out:
        out.write(blocks[0] + '\necho "AVAIL $AVAIL_BYTES"\n')
PYEOF

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); sed 's/^/         /' "$WORK/out"; }

# docker answers the image size. The df in posix/ rejects the GNU options.
mkdir -p "$WORK/gnu" "$WORK/posix" "$WORK/docker-root"
printf '#!/bin/sh\necho 1000\n' > "$WORK/gnu/docker"
cp "$WORK/gnu/docker" "$WORK/posix/docker"
REAL_DF="$(command -v df)"
printf '#!/bin/sh\n[ "$1" = -P ] || { echo "df: unrecognized option" >&2; exit 1; }\nexec "%s" "$@"\n' "$REAL_DF" > "$WORK/posix/df"
chmod +x "$WORK/gnu/docker" "$WORK/posix/docker" "$WORK/posix/df"

for script in docker-build fork-docker-build; do
  echo "- $script"
  for df in gnu posix; do
    for case in "present $WORK/docker-root" "missing $WORK/does-not-exist"; do
      read -r what root <<< "$case"
      sed "s#/var/lib/docker#$root#" "$WORK/$script.sh" > "$WORK/case.sh"
      PRIMARY_TAG=x IMAGE=x PATH="$WORK/$df:$PATH" bash --noprofile --norc -eo pipefail "$WORK/case.sh" > "$WORK/out" 2>&1
      rc=$?
      if [ "$rc" -eq 0 ] && grep -qE '^AVAIL [1-9][0-9]*$' "$WORK/out"; then
        pass "$df df, Docker's data directory $what: free space is known"
      else
        fail "$df df, Docker's data directory $what: free space is known (exit $rc)"
      fi
    done
  done
done

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
