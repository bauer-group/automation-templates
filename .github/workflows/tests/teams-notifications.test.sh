#!/usr/bin/env bash
#
# Regression test for ../teams-notifications.yml and the teams-notification action.
#
# The template is kept working but nothing calls it at the moment, so no real run
# would show a defect. This plays the runner: it evaluates the workflow's real
# expressions for each event a caller can pass on and runs the real step bodies of
# the workflow and of the action. It pins:
#
#   - the workflow starts only when it is called or dispatched, never on its own;
#   - in a called workflow github.event_name is the caller's event: each event
#     starts exactly its job, on the requested runner, with a timeout;
#   - every event type sends one card that is valid JSON and shows the values
#     literally, whether they are ordinary, empty or full of quotes, line breaks,
#     umlauts and shell or expression syntax;
#   - facts, retries, the response output and a missing webhook work as documented.
#
# `curl` and `sleep` are stubbed on PATH: nothing is sent.
#
# Needs bash, jq, yq (mikefarah) and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/teams-notifications.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for tool in jq yq; do
  command -v "$tool" > /dev/null || { echo "FATAL: $tool is required"; exit 1; }
done
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir "$WORK/bin"

# Answers with the next line of $STUB_REPLIES, "<exit code> <status> <body>" (\n in
# the body is a line break), and stores the posted card.
cat > "$WORK/bin/curl" <<'EOF'
#!/usr/bin/env bash
data=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -d) data="$2"; shift ;;
    -X | -H | -w | --max-time) shift ;;
  esac
  shift
done
n=$(( $(find "$STUB_DIR" -name 'card.*' | wc -l) + 1 ))
printf '%s' "$data" > "$STUB_DIR/card.$n"
read -r code status body < <(sed -n "${n}p" <<< "$STUB_REPLIES")
printf '%b' "$body"
printf '\nHTTP_STATUS:%s\nTIME_TOTAL:0.1' "$status"
exit "$code"
EOF
printf '#!/bin/sh\n:\n' > "$WORK/bin/sleep"
chmod +x "$WORK/bin/"*

PATH="$WORK/bin:$PATH" python3 -I - "$SCRIPT_DIR/../../.." "$WORK" "$BASH" <<'PYEOF'
import json
import os
import re
import shutil
import subprocess
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")
ROOT, WORK, BASH = sys.argv[1:4]
failed = 0


def check(label, ok, *detail):
    global failed
    if ok:
        print(f"  ok   {label}")
    else:
        failed += 1
        print(f"  FAIL {label}")
        for line in detail:
            print(f"         {str(line)[:300]}")


def load(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        return yaml.safe_load(handle)


# --- GitHub expressions ---------------------------------------------------------
TOKEN = re.compile(r"\s*(?:(&&|\|\||==|!=|[!(),])|('(?:[^']|'')*')|([A-Za-z_][\w-]*(?:\.(?:\*|[A-Za-z_][\w-]*))*))")


def text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def lookup(value, parts):
    for i, part in enumerate(parts):
        if part == "*":
            return [lookup(item, parts[i + 1:]) for item in value or []]
        value = value.get(part) if isinstance(value, dict) else None
    return value


def equal(left, right):
    if isinstance(left, str) and isinstance(right, str):
        return left.casefold() == right.casefold()
    return left == right


def from_json(value):
    # Operands are evaluated eagerly here, GitHub skips them after a false &&.
    return json.loads(value) if text(value).startswith("[") else None


FUNCTIONS = {
    "format": lambda f, *a: re.sub(r"\{(\d+)\}", lambda m: text(a[int(m[1])]), f),
    "join": lambda items, sep=",": sep.join(text(i) for i in items),
    "toJSON": lambda value: json.dumps(value, ensure_ascii=False),
    "fromJSON": from_json,
    "startsWith": lambda value, prefix: text(value).casefold().startswith(prefix.casefold()),
}


def evaluate(expr, context):
    """&&, || (both return an operand), ==, !=, !, calls; anything unknown is an error."""
    tokens, pos, expr = [], 0, expr.strip()
    while pos < len(expr):
        match = TOKEN.match(expr, pos)
        if not match:
            raise SystemExit(f"FATAL: the test cannot read {expr[pos:pos + 40]!r} - update it")
        tokens.append(match.groups())
        pos = match.end()
    tokens.append((None, None, None))

    def accept(*ops):
        return tokens.pop(0)[0] if tokens[0][0] in ops else None

    def binary(ops, operand):
        value = operand()
        while op := accept(*ops):
            right = operand()
            if op == "||":
                value = value or right
            elif op == "&&":
                value = value and right
            else:
                value = equal(value, right) == (op == "==")
        return value

    def either():
        return binary(["||"], both)

    def both():
        return binary(["&&"], comparison)

    def comparison():
        return binary(["==", "!="], primary)

    def primary():
        if accept("!"):
            return not primary()
        if accept("("):
            value = either()
            assert accept(")"), expr
            return value
        _, string, name = tokens.pop(0)
        if string is not None:
            return string[1:-1].replace("''", "'")
        if name in ("true", "false"):
            return name == "true"
        if name in FUNCTIONS and accept("("):
            args = [either()]
            while accept(","):
                args.append(either())
            assert accept(")"), expr
            return FUNCTIONS[name](*args)
        if name and name.split(".")[0] in context:
            return lookup(context, name.split("."))
        raise SystemExit(f"FATAL: the test does not know {name!r} in {expr!r} - update it")

    value = either()
    assert tokens == [(None, None, None)], expr
    return value


def substitute(template, context):
    whole = re.fullmatch(r"\s*\$\{\{((?:(?!\}\}).)*)\}\}\s*", str(template), re.S)
    if whole:
        return evaluate(whole[1], context)
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: text(evaluate(m[1], context)), str(template), flags=re.S)


def condition(value, context):
    value = str(value).strip()
    return bool(evaluate(value[3:-2] if value.startswith("${{") else value, context))


# --- The runner -------------------------------------------------------------------
def read_outputs(path):
    """name=value and name<<DELIMITER, and the runner's error for any other line."""
    outputs, lines = {}, open(path, encoding="utf-8").read().split("\n")
    lines = lines[:-1] if lines and lines[-1] == "" else lines
    while lines:
        line = lines.pop(0)
        if match := re.match(r"([^=]+?)<<(.+)$", line):
            end = lines.index(match[2])
            outputs[match[1]], lines = "\n".join(lines[:end]), lines[end + 1:]
        elif "=" in line:
            key, _, outputs[key] = line.partition("=")
        elif line:
            raise ValueError(f"Invalid format {line!r}")
    return outputs


def run_script(step, context, cwd, extra):
    """Runs a step the way `shell: bash` does; (exit code, outputs, log)."""
    if "${{" in step["run"]:
        raise SystemExit(f"FATAL: {step['name']} interpolates an expression into its script")
    script, out = os.path.join(WORK, "step.sh"), os.path.join(WORK, "output")
    with open(script, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(step["run"])
    open(out, "w").close()
    env = {**os.environ, **extra, "GITHUB_OUTPUT": out,
           **{k: text(substitute(v, context)) for k, v in (step.get("env") or {}).items()}}
    result = subprocess.run([BASH, "--noprofile", "--norc", "-e", "-o", "pipefail", script],
                            cwd=cwd, env=env, capture_output=True, encoding="utf-8")
    code, log = result.returncode, result.stdout + result.stderr
    try:
        return code, read_outputs(out), log
    except ValueError as error:
        return 1, {}, log + str(error)


ACTION = load(".github/actions/teams-notification/action.yml")
OK = "0 202 "


class Sent:
    """One run of the action."""

    def __init__(self, given, github, replies=OK, cwd=ROOT):
        given = {k: text(v) for k, v in given.items()}
        unknown = set(given) - set(ACTION["inputs"])
        assert not unknown, f"undeclared inputs {unknown}"
        inputs = {k: given.get(k, text(substitute(spec.get("default", ""), {"github": github})))
                  for k, spec in ACTION["inputs"].items()}
        context = {"inputs": inputs, "github": github, "steps": {}}
        stub = os.path.join(WORK, "stub")
        shutil.rmtree(stub, ignore_errors=True)
        os.mkdir(stub)
        self.log, self.code = "", 0
        for step in ACTION["runs"]["steps"]:
            self.code, outputs, log = run_script(step, context, cwd, {"STUB_DIR": stub, "STUB_REPLIES": replies})
            self.log += log
            context["steps"][step["id"]] = {"outputs": outputs}
            if self.code:
                break
        self.outputs = {k: text(substitute(v["value"], context)) for k, v in ACTION["outputs"].items()}
        self.requests = [open(os.path.join(stub, f"card.{n}"), encoding="utf-8").read()
                         for n in range(1, len(os.listdir(stub)) + 1)]

    def card(self):
        """The card that was sent, once, or None if it is not a valid one."""
        try:
            message = json.loads(self.requests[0]) if self.code == 0 and len(self.requests) == 1 else {}
            return message["attachments"][0]["content"] if message["type"] == "message" else None
        except (ValueError, KeyError):
            return None


def texts(node):
    if isinstance(node, dict):
        return [v for k, v in node.items() if k in ("text", "url", "value", "title") and isinstance(v, str)] + \
            [t for v in node.values() for t in texts(v)]
    return [t for v in node for t in texts(v)] if isinstance(node, list) else []


def facts(card):
    return {f["title"]: f["value"] for block in card["body"] if block["type"] == "FactSet" for f in block["facts"]}


# --- Values -------------------------------------------------------------------------
AWKWARD = ("Größe \"quoted\" 'single' \\back\\ $(id) `id` $HOME ${{ x }} %s 100% #1 <at>x</at>\n"
           "EOF\n\n}] , tab\there\r\nemoji 🚀 \u2028 end")
AWKWARD_LINE = AWKWARD.replace("\r\n", " ").replace("\n", " ")
VALUES = {
    "ordinary": ("Fix the login page", "Two lines\nof text", "feature/login"),
    "awkward": (AWKWARD_LINE, AWKWARD, "feat/ä\"'$(id)`id`;&|{}"),
    "empty": ("", None, "main"),
}


def github(event_name, event, ref="refs/heads/main"):
    return {"event_name": event_name, "event": event, "repository": "example-org/example-app",
            "server_url": "https://github.com", "actor": "octocat", "ref": ref, "sha": "0123456789abcdef",
            "ref_name": ref.split("/", 2)[2], "run_id": "42", "workflow": "Notify"}


user = {"login": "octocat", "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4"}


def events(title, body, branch):
    """(what happened, event name, payload, event type that is sent, custom facts on the card)"""
    issue = {"number": 7, "title": title, "body": body, "user": user, "closed_by": user,
             "html_url": "https://github.com/o/r/issues/7", "labels": [{"name": title}, {"name": "bug"}],
             "assignees": [user]}
    pr = {"number": 8, "title": title, "body": body, "user": user, "merged": False, "merged_by": user,
          "html_url": "https://github.com/o/r/pull/8", "head": {"ref": branch, "sha": "f" * 40},
          "base": {"ref": branch}, "additions": 5, "deletions": 2, "commits": 3, "changed_files": 4}
    run = {"name": title, "run_number": 5, "id": 99, "actor": user, "head_branch": branch, "head_sha": "a" * 40,
           "html_url": "https://github.com/o/r/actions/runs/99", "created_at": "2026-12-01T10:00:00Z",
           "updated_at": "2026-12-01T10:05:00Z"}
    release = {"tag_name": branch, "name": title, "body": body, "author": user, "prerelease": False, "draft": False}
    branches = {"Base Branch": branch, "Head Branch": branch, "Changes": "+5 -2"}
    return [
        ("workflow succeeded", "workflow_run", {"workflow_run": {**run, "conclusion": "success"}}, "workflow_success", {}),
        ("workflow failed", "workflow_run", {"workflow_run": {**run, "conclusion": "failure"}}, "workflow_failure", {}),
        ("issue opened", "issues", {"action": "opened", "issue": issue}, "issue_opened",
         {"Labels": f"{title}, bug", "Assignees": "octocat"}),
        ("issue closed", "issues", {"action": "closed", "issue": issue}, "issue_closed", {}),
        ("pull request opened", "pull_request", {"action": "opened", "pull_request": pr}, "pr_opened", branches),
        ("pull request ready", "pull_request", {"action": "ready_for_review", "pull_request": pr}, "pr_opened", {}),
        ("pull request closed", "pull_request", {"action": "closed", "pull_request": pr}, "pr_closed", {}),
        ("pull request merged", "pull_request", {"action": "closed", "pull_request": {**pr, "merged": True}},
         "pr_merged", {"Merged into": branch, "Commits": "3", "Files Changed": "4"}),
        ("push", "push", {"head_commit": {"message": body, "author": {"username": "octocat"}}}, "push",
         {"Commit SHA": "0123456789abcdef"}),
        ("release published", "release", {"action": "published", "release": release}, "release",
         {"Tag": branch, "Prerelease": "false", "Draft": "false"}),
    ]


# --- The workflow -------------------------------------------------------------------
WORKFLOW = load(".github/workflows/teams-notifications.yml")
TRIGGERS = WORKFLOW[True]  # PyYAML reads the key `on` as True
DISPATCH = TRIGGERS["workflow_dispatch"]["inputs"]
JOB_OF = {"workflow_run": "workflow-notifications", "issues": "issue-notifications",
          "pull_request": "pr-notifications", "push": "push-notifications",
          "release": "release-notifications", "workflow_dispatch": "test-notifications"}


def workflow_context(github_context, inputs, variables=None):
    defaults = {k: spec.get("default") for k, spec in TRIGGERS["workflow_call"]["inputs"].items()}
    context = {"github": github_context, "inputs": {**defaults, **inputs}, "vars": variables or {},
               "secrets": {"TEAMS_WEBHOOK_URL": "https://example.invalid/hook"}, "steps": {}}
    context["env"] = {k: text(substitute(v, context)) for k, v in WORKFLOW["env"].items()}
    return context


def started(context):
    return [name for name, job in WORKFLOW["jobs"].items() if condition(job["if"], context)]


def run_job(name, context):
    """Runs the job; [(event type, Sent)] of its notification steps."""
    sent = []
    for step in WORKFLOW["jobs"][name]["steps"]:
        if "if" in step and not condition(step["if"], context):
            continue
        if "run" in step:
            code, outputs, log = run_script(step, context, ROOT, {})
            assert code == 0, log
            context["steps"][step["id"]] = {"outputs": outputs}
        elif step["uses"].startswith("bauer-group/automation-templates/.github/actions/teams-notification@"):
            given = {k: text(substitute(v, context)) for k, v in step["with"].items()}
            sent.append((given["event-type"], Sent(given, context["github"])))
    return sent


print("triggers and jobs")
check("starts only when called or dispatched", set(TRIGGERS) == {"workflow_call", "workflow_dispatch"}, list(TRIGGERS))
for event_name, job in JOB_OF.items():
    got = started(workflow_context(github(event_name, {}), {}))
    check(f"a caller's {event_name} event starts {job} only", got == [job], got)
check("a caller's schedule event starts no job", started(workflow_context(github("schedule", {}), {})) == [])
for name, job in WORKFLOW["jobs"].items():
    runners = [substitute(job["runs-on"], {"github": github("push", {}), "inputs": inputs}) for inputs in (
        {}, {"runs-on": "ubuntu-24.04"}, {"runs-on": '["self-hosted", "linux"]'})]
    check(f"{name}: runner as requested, ubuntu-latest when dispatched",
          runners == ["ubuntu-latest", "ubuntu-24.04", ["self-hosted", "linux"]], runners)
    check(f"{name}: has a timeout", isinstance(job.get("timeout-minutes"), int))

print("notification level")
for label, inputs, variables, want in (
    ("default", {}, {}, "errors-only"),
    ("input all", {"notification-level": "all"}, {}, "all"),
    ("repository variable all", {}, {"TEAMS_NOTIFICATION_LEVEL": "all"}, "all"),
    ("input wins over the variable", {"notification-level": "errors-only"}, {"TEAMS_NOTIFICATION_LEVEL": "all"}, "errors-only"),
):
    got = workflow_context(github("push", {}), inputs, variables)["env"]["NOTIFICATION_LEVEL"]
    check(f"{label} -> {want}", got == want, got)
for what, event_name, event, event_type, _ in events(*VALUES["ordinary"]):
    sent = run_job(JOB_OF[event_name], workflow_context(github(event_name, event), {}))
    want = [event_type] if event_type == "workflow_failure" else []
    check(f"errors-only, {what}: {'one card' if want else 'nothing'} is sent", [t for t, _ in sent] == want, sent)

for kind, (title, body, branch) in VALUES.items():
    print(f"a caller's events, {kind} values")
    for what, event_name, event, event_type, custom in events(title, body, branch):
        ref = f"refs/heads/{branch}"
        sent = run_job(JOB_OF[event_name], workflow_context(github(event_name, event, ref), {"notification-level": "all"}))
        check(f"{what}: sends one {event_type}", [t for t, _ in sent] == [event_type], [t for t, _ in sent])
        card = sent[0][1].card() if sent else None
        check(f"{what}: the card is valid", card is not None, sent and sent[0][1].log[-300:])
        if card is None:
            continue
        shown = "\n".join(texts(card))
        # A push has no title; a workflow run has no body.
        literal = [branch if event_name == "push" else title] + ([body] if event_type in (
            "issue_opened", "pr_opened", "push", "release") and what != "pull request ready" and body else [])
        check(f"{what}: values are shown literally", all(v in shown for v in literal), literal, shown)
        check(f"{what}: custom facts are shown", custom.items() <= facts(card).items(), custom, facts(card))

print("manual test run")
for option in DISPATCH["event-type"]["options"]:
    for kind in ("ordinary", "awkward"):
        inputs = {"notification-level": DISPATCH["notification-level"]["default"], "event-type": option,
                  "test-message": VALUES[kind][0]}
        context = workflow_context(github("workflow_dispatch", {"inputs": inputs}), inputs)
        sent = run_job("test-notifications", context)
        card = sent[0][1].card() if len(sent) == 1 else None
        check(f"{option}, {kind} message: one valid card", card is not None and VALUES[kind][0] in texts(card),
              sent and sent[0][1].log[-300:])

# --- The action ---------------------------------------------------------------------
EVENT = github("push", {})
TYPES = re.search(r"\((.*)\)", ACTION["inputs"]["event-type"]["description"])[1].split(", ")
check("the manual run offers every event type of the action", sorted(DISPATCH["event-type"]["options"]) == sorted(TYPES), TYPES)
CUSTOM = [{"title": AWKWARD_LINE, "value": AWKWARD}, {"title": "Count", "value": 3}, {"title": "None", "value": None}]
FREE = ["title", "summary", "details", "repository-name", "actor", "logs-title", "workflow-logs", "pr-number",
        "issue-number", "run-url", "pr-url", "issue-url"]
BASE = {"webhook-url": "https://example.invalid/hook", "event-type": "push"}
for kind, value in (("awkward", AWKWARD), ("empty", "")):
    print(f"the action, every input {kind}")
    for event_type in TYPES:
        sent = Sent({**BASE, "event-type": event_type, "show-logs": "true", "custom-facts": json.dumps(CUSTOM) if value else "",
                     **{name: value for name in FREE}}, EVENT)
        card = sent.card()
        ok = card is not None and (not value or sum(value in t for t in texts(card)) >= len(FREE))
        check(f"{event_type}: valid card, values literal", ok, sent.log[-300:])
        if value and card:
            want = {AWKWARD_LINE: AWKWARD, "Count": "3", "None": ""}
            check(f"{event_type}: custom facts are text", want.items() <= facts(card).items(), facts(card))

print("the action, facts")
for label, bad in (("not JSON", '[{"title": "a "b""}]'), ("not a list", '{"title": "a", "value": "b"}'),
                   ("not a list of objects", '["a", 1]')):
    sent = Sent({**BASE, "custom-facts": bad}, EVENT)
    check(f"custom-facts that are {label}: sent without them, with a warning",
          sent.card() is not None and list(facts(sent.card())) == ["🔗 Commit SHA:"] and "::warning" in sent.log, sent.log)
caller = os.path.join(WORK, "caller")
os.makedirs(os.path.join(caller, ".github/config/teams-notification"))
for value in ("true", "false"):
    with open(os.path.join(caller, ".github/config/teams-notification/quiet.yml"), "w", encoding="utf-8") as handle:
        handle.write(f"features:\n  facts: {value}\n")
    card = Sent({**BASE, "config-file": "quiet"}, EVENT, cwd=caller).card()
    check(f"features.facts: {value} is honoured", card is not None and bool(facts(card)) == (value == "true"))
card = Sent({**BASE, "config-file": "absent"}, EVENT, cwd=caller).card()
check("no configuration file: defaults", card is not None and bool(facts(card)))
check("a config-file with a path is rejected", Sent({**BASE, "config-file": "../x"}, EVENT).code != 0)

print("the action, delivery")
sent = Sent(BASE, EVENT, "0 500 busy\n28 000 \n" + OK)
check("retried after an error status and after a network failure",
      (sent.code, len(sent.requests), sent.outputs["status"]) == (0, 3, "success"), sent.log[-300:])
sent = Sent({**BASE, "retry-count": "2"}, EVENT, "0 500 busy\n" * 9)
check("gives up after retry-count retries, status failed",
      (sent.code, len(sent.requests), sent.outputs["status"]) == (1, 3, "failed"), sent.outputs["status"], sent.log[-300:])
sent = Sent({**BASE, "enable-retry": "false"}, EVENT, "0 500 busy\n" * 9)
check("no retry when disabled, status failed",
      (sent.code, len(sent.requests), sent.outputs["status"], sent.outputs["response"])
      == (1, 1, "failed", "Failed after 1 attempts"), sent.outputs["response"], sent.log[-300:])
sent = Sent(BASE, EVENT, "0 200 first\\nstatus=forged\\nlast")
check("a response of several lines becomes the response output",
      (sent.code, sent.outputs["status"], sent.outputs["response"]) == (0, "success", "first\nstatus=forged\nlast"),
      sent.outputs["status"], sent.outputs["response"], sent.log[-300:])
sent = Sent({**BASE, "webhook-url": ""}, EVENT)
check("no webhook: skipped with a warning, nothing sent",
      (sent.code, sent.requests, sent.outputs["status"]) == (0, [], "skipped") and "::warning" in sent.log, sent.log)

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
