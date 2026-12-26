#!/usr/bin/env bash
#
# Regression test for values in the shipped examples that no linter knows.
#
#   - config-profile of modules-repository-cleanup.yml: scheduled-maintenance.yml
#     passed 'maintenance', which the module rejects, so the example failed for
#     everyone who copied it. The module's real check runs on every example's value.
#   - runner labels: kernel-module.yml used ubuntu-22.04, which GitHub retires on
#     2027-04-17 (actions/runner-images#14254). actionlint only learns of a retired
#     label with a later release.
#
# Needs bash and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/example-values.test.sh

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }
cd "$ROOT" || exit 1
FAILED=0
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# Writes the module's validation step with its other inputs filled in, and prints
# "<file> <profile>" for every example that calls the module.
CALLS=$(python3 -I - "$WORK/validate.sh" <<'PYEOF'
import glob, re, sys, yaml
load = lambda path: yaml.safe_load(open(path, encoding="utf-8"))
module = load(".github/workflows/modules-repository-cleanup.yml")
inputs = module[True]["workflow_call"]["inputs"]
step = next(s for s in module["jobs"]["pre-flight-check"]["steps"] if s.get("id") == "validation")
fill = lambda text: re.sub(r"\$\{\{ inputs\.([\w-]+) \}\}", lambda m: str(inputs[m[1]]["default"]).lower(), text)
with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as script:
    script.write("INPUT_INCLUDE_PATTERNS='[]'\nINPUT_EXCLUDE_PATTERNS='[]'\n")
    script.write(fill(step["run"].replace("${{ inputs.cleanup-workflow-runs }}", "true")))
for path in sorted(glob.glob("github/workflows/examples/**/*.yml", recursive=True)):
    for job in (load(path).get("jobs") or {}).values():
        if "/modules-repository-cleanup.yml@" in str(job.get("uses")):
            print(path, job["with"].get("config-profile", inputs["config-profile"]["default"]), end="\n")
PYEOF
) || exit 1

accepts() { INPUT_CONFIG_PROFILE="$1" GITHUB_OUTPUT="$WORK/output" bash -e "$WORK/validate.sh" > "$WORK/log" 2>&1; }

if [ -z "$CALLS" ]; then
  echo "FAIL no example calls modules-repository-cleanup.yml - moved? update this test"
  FAILED=1
fi
while read -r file profile; do
  profile="${profile%$'\r'}"
  if accepts "$profile"; then
    echo "ok   $file: profile '$profile' is accepted"
  else
    echo "FAIL $file: profile '$profile' is rejected"
    sed 's/^/       /' "$WORK/log"
    FAILED=$((FAILED + 1))
  fi
done <<< "$CALLS"
if accepts no-such-profile; then
  echo "FAIL the check accepts any profile - this test proves nothing any more"
  FAILED=$((FAILED + 1))
fi

RETIRED='\b(ubuntu-(20|22)\.04|windows-2019|macos-1[1-4])\b'
if FOUND=$(grep -rnE --include='*.yml' "^[^#]*$RETIRED" .github github); then
  echo "FAIL a runner image that GitHub retired or is about to retire is used:"
  sed 's/^/       /' <<< "$FOUND"
  FAILED=$((FAILED + 1))
else
  echo "ok   no workflow or example uses a retired runner image"
fi

echo
if [ "$FAILED" -eq 0 ]; then echo "all checks passed"; else echo "$FAILED check(s) failed"; fi
[ "$FAILED" -eq 0 ]
