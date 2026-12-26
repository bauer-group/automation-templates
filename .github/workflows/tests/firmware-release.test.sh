#!/usr/bin/env bash
#
# Behavioural test for the step "Publish Release" of ../firmware-release.yml.
#
# The step meets a release in different states, and it may run again after it failed
# halfway. This pins what it does with each of them:
#
#   - no release: a draft with a mark, the files, published last
#   - our own draft of the same commit: finished and published
#   - our own draft of another commit: refused, nothing is changed
#   - a draft of somebody else: gets the files and stays a draft
#   - a published release: gets the files
#   - the upload fails, then the job runs again: a published release with all files
#   - any other error of gh stops the step before it creates something
#
# The real step runs through tools/run_workflow_step.py with a stand-in for gh, which
# keeps the release in a file. Like the real one, it fails without GH_REPO, because the
# job has no checkout.
#
# Needs bash and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/firmware-release.test.sh

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

COMMIT=0123456789abcdef0123456789abcdef01234567
OTHER=fedcba9876543210fedcba9876543210fedcba98
MARK="<!-- firmware-release $COMMIT -->"

mkdir "$WORK/bin" "$WORK/job" "$WORK/job/firmware-release"
for NAME in app.bin app.zip SHA256SUMS; do echo "$NAME" > "$WORK/job/firmware-release/$NAME"; done

cat > "$WORK/bin/gh.py" <<'STUB'
import json, os, sys
from pathlib import Path

def stop(text, code=1):
    print(text, file=sys.stderr)
    sys.exit(code)

args, state, broken = sys.argv[1:], Path(os.environ["GH_STATE"]), os.environ.get("GH_BROKEN", "")
with open(os.environ["GH_CALLS"], "a", encoding="utf-8") as log:
    log.write(" ".join(args[:2]) + "\n")
if not os.environ.get("GH_REPO") or not os.environ.get("GH_TOKEN"):
    stop("fatal: not a git repository (or any of the parent directories): .git")
if args[:1] != ["release"] or args[2] != "v1.4.0":
    stop(f"unexpected call: gh {' '.join(args)}", 2)
command, options = args[1], args[3:]
release = json.loads(state.read_text(encoding="utf-8")) if state.exists() else None
if command == "view" and broken == "view":
    stop("HTTP 502: Bad Gateway (https://api.github.com/graphql)")
if command == "create":
    if release:
        stop("a release with the same tag name already exists: v1.4.0")
    if not {"--verify-tag", "--draft", "--generate-notes"} <= set(options):
        stop(f"create without a safe option: {options}", 2)
    notes = options[options.index("--notes") + 1] + "\n## What's Changed"
    release = {"isDraft": True, "body": notes, "files": [], "prerelease": "--prerelease" in options}
elif not release:
    stop("release not found")
elif command == "view" and options == ["--json", "isDraft,body"]:
    print(json.dumps({key: release[key] for key in ("isDraft", "body")}))
elif command == "view" and options == ["--json", "url", "--jq", ".url"]:
    print("https://github.com/owner/repo/releases/" + ("untagged-1" if release["isDraft"] else "tag/v1.4.0"))
elif command == "upload":
    files = [Path(option) for option in options if not option.startswith("--")]
    for number, file in enumerate(files):
        if broken == "upload" and number:
            state.write_text(json.dumps(release), encoding="utf-8")
            stop("HTTP 500 while uploading")
        if not file.is_file():
            stop(f"no matches found for `{file}`")
        if file.name in release["files"] and "--clobber" not in options:
            stop("asset under the same name already exists")
        release["files"] = sorted({*release["files"], file.name})
elif command == "edit" and options == ["--draft=false"]:
    release["isDraft"] = False
else:
    stop(f"unexpected call: gh {' '.join(args)}", 2)
state.write_text(json.dumps(release), encoding="utf-8")
STUB
printf '#!/usr/bin/env bash\nexec python3 -I -X utf8 "%s/bin/gh.py" "$@"\n' "$WORK" > "$WORK/bin/gh"
chmod +x "$WORK/bin/gh"

export GH_STATE="$WORK/release.json" GH_CALLS="$WORK/calls.txt"
export FIRMWARE_TOOLS="$ROOT/.github/firmware" RUNNER_TEMP="$WORK" GITHUB_WORKSPACE="$WORK/job"
export GITHUB_OUTPUT="$WORK/output.txt" GITHUB_STEP_SUMMARY="$WORK/summary.md"
FAILED=0

# publish <variable=value>... : runs the real step
publish() {
  : > "$GITHUB_OUTPUT"; : > "$GITHUB_STEP_SUMMARY"; : > "$GH_CALLS"
  env "$@" PATH="$WORK/bin:$PATH" python3 -I "$ROOT/tools/run_workflow_step.py" "$ROOT/.github/workflows/firmware-release.yml" \
    release publish --env INPUT_TAG=v1.4.0 --env "FIRMWARE_COMMIT=$COMMIT" --env "FIRMWARE_PRERELEASE=${PRERELEASE:-false}" \
    --env GH_TOKEN=token --env "GH_REPO=${REPOSITORY-owner/repo}" > "$WORK/log.txt" 2>&1
  CODE=$?
}

release() { # <draft: true or false> <notes> : what is on GitHub before
  python3 -I -c 'import json, sys; print(json.dumps({"isDraft": sys.argv[1] == "true", "body": sys.argv[2], "files": ["app.bin"], "prerelease": False}))' \
    "$1" "$2" > "$GH_STATE"
}

# check <description> <condition in Python: r = release, o = outputs, c = calls, code, log, summary>
check() {
  if python3 -I -X utf8 - "$2" "$CODE" "$GH_STATE" "$GITHUB_OUTPUT" "$GH_CALLS" "$WORK/log.txt" "$GITHUB_STEP_SUMMARY" <<'PYEOF'
import json, sys
from pathlib import Path
condition, code, state, *texts = sys.argv[1:]
r = json.loads(Path(state).read_text(encoding="utf-8")) if Path(state).exists() else None
output, calls, log, summary = (Path(path).read_text(encoding="utf-8") for path in texts)
values = {"r": r, "o": dict(line.split("=", 1) for line in output.splitlines()), "c": calls.splitlines(), "code": int(code),
          "log": log, "summary": summary, "ALL": ["SHA256SUMS", "app.bin", "app.zip"]}
sys.exit(0 if eval(condition, values) else 1)
PYEOF
  then echo "  ok   $1"
  else echo "  FAIL $1"; sed 's/^/         /' "$WORK/log.txt" "$GITHUB_OUTPUT"; cat "$GH_STATE" 2> /dev/null; FAILED=$((FAILED + 1)); fi
}

echo "No release"
rm -f "$GH_STATE"
publish
check "is created with all files and published" 'code == 0 and not r["isDraft"] and r["files"] == ALL'
check "is published last" 'c == ["release view", "release create", "release upload", "release edit", "release view"]'
check "has the mark in its notes" "r['body'].startswith('$MARK')"
check "outputs name the public address" 'o == {"published": "true", "release-url": "https://github.com/owner/repo/releases/tag/v1.4.0"}'
check "is no prerelease" 'not r["prerelease"]'
rm -f "$GH_STATE"
PRERELEASE=true publish
check "a version with a suffix is a prerelease" 'code == 0 and r["prerelease"]'

echo "Draft of this workflow"
release true "$MARK"
publish
check "same commit: is finished and published" 'code == 0 and not r["isDraft"] and r["files"] == ALL and "release create" not in c'
release true "<!-- firmware-release $OTHER -->"
publish
check "other commit: is refused and not changed" 'code != 0 and r["isDraft"] and r["files"] == ["app.bin"] and c == ["release view"]'
check "other commit: the message says what to do" '"belongs to commit fedcba9. Delete it and run the job again" in log'

echo "Draft of somebody else"
release true "My notes"
publish
check "gets the files and stays a draft" 'code == 0 and r["isDraft"] and r["files"] == ALL and "release edit" not in c'
check "the output and the summary say so" 'o["published"] == "false" and "publish it by hand" in summary'

echo "Published release"
release false "Notes of semantic-release"
publish
check "gets the files" 'code == 0 and r["files"] == ALL and o["published"] == "true" and r["body"] == "Notes of semantic-release"'
publish
check "a second run ends the same" 'code == 0 and r["files"] == ALL and not r["isDraft"]'

echo "Upload fails, then the job runs again"
rm -f "$GH_STATE"
publish GH_BROKEN=upload
check "first run: fails, and nobody sees the release" 'code != 0 and r["isDraft"] and r["files"] != ALL and not o'
publish
check "second run: a published release with all files" 'code == 0 and not r["isDraft"] and r["files"] == ALL'

echo "Errors of gh"
rm -f "$GH_STATE"
publish GH_BROKEN=view
check "an error that is not \"release not found\" creates nothing" 'code != 0 and r is None and c == ["release view"] and "502" in log'
REPOSITORY="" publish
check "without GH_REPO the step fails" 'code != 0 and r is None and "not a git repository" in log'

echo
if [ "$FAILED" -eq 0 ]; then echo "all checks passed"; else echo "$FAILED check(s) failed"; exit 1; fi
