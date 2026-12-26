#!/usr/bin/env bash
#
# Behavioural test for the steps "Check Release", "Publish Release" and "Write Summary" of ../firmware-release.yml.
#
# The steps meet a release in different states, and the job may run again after it failed
# halfway. This pins what they do with each of them:
#
#   - no release: a draft with a mark, the files, published last
#   - our own draft of the same commit: finished and published
#   - our own draft of another commit: refused, nothing is changed
#   - a draft of somebody else: gets the files and stays a draft
#   - a published release: gets the files that are missing, and no file is ever replaced
#   - the upload fails, then the job runs again: a published release with all files
#   - any other error of gh stops the job before it creates something
#
# Check Release comes before the attestation, which cannot be deleted. So whatever Publish
# Release refuses, Check Release has to refuse as well: publish() below runs both.
#
# The command in the summary has to name the repository of this workflow: the proof of origin is signed there and not in
# the repository of the caller, and gh accepts only a signer that it was told.
#
# The real steps run through tools/run_workflow_step.py with a stand-in for gh, which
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
import hashlib, json, os, sys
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
    release = {"isDraft": True, "body": notes, "author": {"login": "github-actions[bot]"}, "assets": [],
               "prerelease": "--prerelease" in options}
elif not release:
    stop("release not found")
elif command == "view" and options == ["--json", "isDraft,body,author,assets"]:
    print(json.dumps({key: release[key] for key in options[1].split(",")}))
elif command == "view" and options == ["--json", "url", "--jq", ".url"]:
    print("https://github.com/owner/repo/releases/" + ("untagged-1" if release["isDraft"] else "tag/v1.4.0"))
elif command == "upload":
    files = [Path(option) for option in options if not option.startswith("--")]
    if "--clobber" in options and not release["isDraft"]:
        stop("a published file must never be replaced", 2)
    if not files:
        stop("upload needs a file")
    for number, file in enumerate(files):
        if broken == "upload" and number:
            state.write_text(json.dumps(release), encoding="utf-8")
            stop("HTTP 500 while uploading")
        if not file.is_file():
            stop(f"no matches found for `{file}`")
        others = [asset for asset in release["assets"] if asset["name"] != file.name]
        if len(others) < len(release["assets"]) and "--clobber" not in options:
            stop("asset under the same name already exists")
        digest = "sha256:" + hashlib.sha256(file.read_bytes()).hexdigest()
        release["assets"] = [*others, {"name": file.name, "state": "uploaded", "digest": digest}]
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

# run_step <id> <options for run_workflow_step.py>...
run_step() {
  local STEP="$1"
  shift
  PATH="$WORK/bin:$PATH" python3 -I "$ROOT/tools/run_workflow_step.py" "$ROOT/.github/workflows/firmware-release.yml" \
    release "$STEP" --env INPUT_TAG=v1.4.0 --env "FIRMWARE_COMMIT=$COMMIT" --env GH_TOKEN=token \
    --env "GH_REPO=${REPOSITORY-owner/repo}" "$@" > "$WORK/log.txt" 2>&1
}

# publish : runs both steps. CHECKED and CODE are their exit codes. The second one runs in any case: the release
# can change between them, so it has to refuse on its own.
publish() {
  : > "$GH_CALLS"
  run_step check
  CHECKED=$?
  [ "$(tr '\n' ' ' < "$GH_CALLS")" = "release view " ] || { echo "  FAIL Check Release did more than look"; FAILED=$((FAILED + 1)); }
  : > "$GITHUB_OUTPUT"; : > "$GITHUB_STEP_SUMMARY"; : > "$GH_CALLS"
  run_step publish --env "FIRMWARE_PRERELEASE=${PRERELEASE:-false}"
  CODE=$?
}

# release <draft: true or false> <notes> <assets in Python: d = digests of our files> : what is on GitHub before
AUTHOR="github-actions[bot]"
release() {
  python3 -I -X utf8 - "$1" "$2" "$3" "$AUTHOR" "$WORK/job/firmware-release" > "$GH_STATE" <<'PYEOF'
import hashlib, json, sys
from pathlib import Path
draft, notes, assets, author, folder = sys.argv[1:]
digests = {path.name: "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() for path in Path(folder).iterdir()}
attached = [{"name": name, "state": "uploaded", "digest": digest} for name, digest in eval(assets, {"d": digests}).items()]
release = {"isDraft": draft == "true", "body": notes, "author": {"login": author}, "assets": attached, "prerelease": False}
sys.stdout.write(json.dumps(release))   # without a line break, like the stand-in for gh
PYEOF
  cp "$GH_STATE" "$WORK/before.json"
}
OLD='{"app.bin": "sha256:old"}'

# check <description> <condition in Python: r = release, files, o = outputs, c = calls, code, checked, log, summary>
check() {
  if python3 -I -X utf8 - "$2" "$CODE" "$CHECKED" "$GH_STATE" "$GITHUB_OUTPUT" "$GH_CALLS" "$WORK/log.txt" "$GITHUB_STEP_SUMMARY" <<'PYEOF'
import json, sys
from pathlib import Path
condition, code, checked, state, *texts = sys.argv[1:]
r = json.loads(Path(state).read_text(encoding="utf-8")) if Path(state).exists() else None
output, calls, log, summary = (Path(path).read_text(encoding="utf-8") for path in texts)
values = {"r": r, "o": dict(line.split("=", 1) for line in output.splitlines()), "c": calls.splitlines(), "code": int(code),
          "checked": int(checked), "log": log, "summary": summary, "ALL": ["SHA256SUMS", "app.bin", "app.zip"],
          "files": sorted(asset["name"] for asset in r["assets"]) if r else None}
sys.exit(0 if eval(condition, values) else 1)
PYEOF
  then echo "  ok   $1"
  else echo "  FAIL $1 (exit codes $CHECKED and $CODE)"; sed 's/^/         /' "$WORK/log.txt" "$GITHUB_OUTPUT"; cat "$GH_STATE" 2> /dev/null; FAILED=$((FAILED + 1)); fi
}

# refused <description> <expected message> : both steps stop, and the release is as before
refused() {
  check "$1" "code == 1 and checked == 1 and c == ['release view'] and '''$2''' in log"
  cmp -s "$GH_STATE" "$WORK/before.json" || { echo "  FAIL $1: the release has changed"; FAILED=$((FAILED + 1)); }
}

echo "No release"
rm -f "$GH_STATE"
publish
check "is created with all files and published" 'code == 0 and checked == 0 and not r["isDraft"] and files == ALL'
check "is published last" 'c == ["release view", "release create", "release upload", "release edit", "release view"]'
check "has the mark in its notes" "r['body'].startswith('$MARK')"
check "outputs name the public address" 'o == {"published": "true", "release-url": "https://github.com/owner/repo/releases/tag/v1.4.0"}'
check "is no prerelease" 'not r["prerelease"]'
rm -f "$GH_STATE"
PRERELEASE=true publish
check "a version with a suffix is a prerelease" 'code == 0 and r["prerelease"]'

echo "Draft of this workflow"
release true "$MARK" "$OLD"
publish
check "same commit: is finished and published" 'code == 0 and not r["isDraft"] and files == ALL and "release create" not in c'
check "same commit: the old file is replaced" '"sha256:old" not in str(r)'
release true "<!-- firmware-release $OTHER -->" "$OLD"
publish
refused "other commit: is refused and not changed" "The draft v1.4.0 belongs to commit fedcba9. Delete it and run the job again."

echo "Draft of somebody else"
release true "My notes" "$OLD"
publish
check "gets the files and stays a draft" 'code == 0 and r["isDraft"] and files == ALL and "release edit" not in c'
check "the output and the summary say so" 'o["published"] == "false" and "publish it by hand" in summary'
release true "## What's Changed
* fix: $MARK" '{}'
publish
check "a mark in the title of a pull request does not publish it" 'code == 0 and r["isDraft"] and o["published"] == "false"'
release true "## What's Changed
* fix: <!-- firmware-release $OTHER -->" '{}'
publish
check "a mark of another commit there does not stop the release" 'code == 0 and r["isDraft"] and files == ALL'
AUTHOR=somebody release true "$MARK" '{}'
publish
check "a mark at the start, but made by a person: stays a draft" 'code == 0 and r["isDraft"] and o["published"] == "false"'

echo "Published release"
release false "Notes of semantic-release" '{}'
publish
check "gets the files" 'code == 0 and files == ALL and o["published"] == "true" and r["body"] == "Notes of semantic-release"'
publish
check "a second run changes nothing" 'code == 0 and c == ["release view"] * 2 and files == ALL and o["published"] == "true"'
release false "$MARK" '{"app.bin": d["app.bin"], "notes.pdf": "sha256:1"}'
publish
check "after half an upload: gets the rest, other files stay" 'code == 0 and files == sorted([*ALL, "notes.pdf"])'
release false "" "$OLD"
publish
refused "other content: is refused and not changed" "is published and has other content in app.bin. A published file is never replaced"
release false "" '{"app.bin": d["app.bin"], "app.zip": None}'
publish
refused "a file without a checksum: is refused" "has other content in app.zip"
release false "<!-- firmware-release $OTHER -->" '{}'
publish
refused "made by this workflow for another commit: is refused" "The published release v1.4.0 belongs to commit fedcba9. Release a new version."
release false "* fix: <!-- firmware-release $OTHER -->" '{}'
publish
check "a mark in the title of a pull request does not stop the release" 'code == 0 and files == ALL'
release false "" '{}'
python3 -I - "$GH_STATE" <<'PYEOF'
import json, sys
release = json.load(open(sys.argv[1]))
release["assets"] = [{"name": "app.bin", "state": "starter", "digest": None}]
json.dump(release, open(sys.argv[1], "w"))
PYEOF
cp "$GH_STATE" "$WORK/before.json"
publish
refused "an interrupted upload of a file: the message says what to do" "The upload of app.bin to the published release v1.4.0 was interrupted. Delete"

echo "Upload fails, then the job runs again"
rm -f "$GH_STATE"
GH_BROKEN=upload publish
check "first run: fails, and nobody sees the release" 'code != 0 and r["isDraft"] and files != ALL and not o'
publish
check "second run: a published release with all files" 'code == 0 and not r["isDraft"] and files == ALL'
release false "Notes of semantic-release" '{}'
GH_BROKEN=upload publish
check "into a published release: fails with a part of the files" 'code != 0 and len(files) == 1 and not o'
publish
check "second run: the missing files are added" 'code == 0 and files == ALL'

echo "Errors of gh"
rm -f "$GH_STATE"
GH_BROKEN=view publish
check "an error that is not \"release not found\" creates nothing" 'code != 0 and checked != 0 and r is None and c == ["release view"] and "502" in log'
REPOSITORY="" publish
check "without GH_REPO the steps fail" 'code != 0 and checked != 0 and r is None and "not a git repository" in log'

echo "Summary"
# summary <dry-run> <attested>
summary() {
  : > "$GITHUB_STEP_SUMMARY"
  python3 -I "$ROOT/tools/run_workflow_step.py" "$ROOT/.github/workflows/firmware-release.yml" release summary \
    --env "FIRMWARE_COMMIT=$COMMIT" --env "INPUT_DRY_RUN=$1" --env "FIRMWARE_ATTESTED=$2" \
    --env FIRMWARE_REPOSITORY=owner/gateway --env FIRMWARE_SIGNER=templates/firmware > "$WORK/log.txt" 2>&1
  CODE=$?
}
summary false true
check "the command names the caller and the signer" \
  'code == 0 and "`gh attestation verify <file> --repo owner/gateway --signer-repo templates/firmware`" in summary'
summary false false
check "without a proof of origin there is no command" 'code == 0 and "No attestation" in summary and "gh " not in summary'
summary true false
check "a dry run says so" 'code == 0 and "Dry run" in summary and "gh " not in summary'

echo
if [ "$FAILED" -eq 0 ]; then echo "all checks passed"; else echo "$FAILED check(s) failed"; exit 1; fi
