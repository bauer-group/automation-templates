"""Report an actionlint release newer than the default of modules-validate-workflows.yml.

The default is pinned with its checksum and callers inherit it, so somebody has to
notice a new release. actionlint-update.yml runs this weekly, in two jobs, because
nobody has reviewed a new release yet and it must not run next to a token that can
write:

  fetch DIR   Without a newer release it does nothing. With one, it downloads that
              release to DIR and sets the output version. Token: contents: read.
  lint DIR    Runs that release over this repository with the settings of
              workflow-validation.yml and sets the output findings. No token.
  report      In a job of its own that never runs the release: validates VERSION and
              FINDINGS, takes everything else from GitHub itself, and opens or
              updates a single issue. Token: issues: write.

A new release never fails the run; a download whose checksum does not match does.

fetch and report need the gh CLI (GH_TOKEN; report also GH_REPO), all need PyYAML.
Usage, from the repository root:  python3 -I tools/actionlint_update.py COMMAND
"""
from __future__ import annotations

import glob
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

UPSTREAM = "rhysd/actionlint"
MODULE = ".github/workflows/modules-validate-workflows.yml"
CALLER = ".github/workflows/workflow-validation.yml"
MARKER = re.compile(r"<!-- actionlint-update: ([0-9.]+) -->")
VERSION = re.compile(r"([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})")
FINDINGS = re.compile(r"[0-9]{1,6}")


def gh(*args: str, stdin: Optional[str] = None) -> str:
    return subprocess.run(["gh", *args], input=stdin, check=True, stdout=subprocess.PIPE,
                          encoding="utf-8", timeout=300).stdout


def parse(version: str) -> Optional[Tuple[int, ...]]:
    match = VERSION.fullmatch(version)
    return tuple(int(part) for part in match.groups()) if match else None


def is_newer(latest: str, default: str) -> bool:
    return parse(latest) is not None and parse(latest) > parse(default)


def decide(default: str, latest: str, issues: List[Dict]) -> Tuple[str, Optional[int]]:
    """("none" | "create" | "update", issue number), from this workflow's own issues."""
    if not is_newer(latest, default):
        return "none", None
    reports = [(issue, match[1]) for issue in issues if (match := MARKER.search(issue["body"] or ""))]
    for issue, _ in reports:
        if issue["state"] == "open":
            return "update", issue["number"]
    # Closed by hand for this very release: the decision stands until the next one.
    if any(version == latest for _, version in reports):
        return "none", None
    return "create", None


def latest_release() -> str:
    return gh("api", f"repos/{UPSTREAM}/releases/latest", "--jq", ".tag_name").strip().removeprefix("v")


def download(version: str) -> Optional[Tuple[bytes, str]]:
    """The release's tarball and its sha256, or None if assets are missing. Unpacks nothing."""
    tarball, checksums = f"actionlint_{version}_linux_amd64.tar.gz", f"actionlint_{version}_checksums.txt"
    names = gh("release", "view", f"v{version}", "-R", UPSTREAM, "--json", "assets",
               "--jq", ".assets[].name").split()
    if tarball not in names or checksums not in names:
        print(f"::warning title=actionlint::Release {version} has no linux_amd64 tarball or checksums yet.")
        return None
    with tempfile.TemporaryDirectory() as work:
        gh("release", "download", f"v{version}", "-R", UPSTREAM, "-D", work, "-p", tarball, "-p", checksums)
        data = Path(work, tarball).read_bytes()
        listed = Path(work, checksums).read_text(encoding="utf-8").splitlines()
    digest = hashlib.sha256(data).hexdigest()
    if f"{digest}  {tarball}" not in listed:
        raise SystemExit(f"::error title=actionlint::{tarball} does not match {checksums} of its release")
    return data, digest


def module_inputs() -> Dict:
    # PyYAML reads the key `on` as True.
    return yaml.safe_load(Path(MODULE).read_text(encoding="utf-8"))[True]["workflow_call"]["inputs"]


def default_version() -> str:
    return module_inputs()["actionlint-version"]["default"]


def set_output(name: str, value: str) -> None:
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"{name}={value}\n")


def fetch(directory: str) -> None:
    default, latest = default_version(), latest_release()
    if not is_newer(latest, default):
        print(f"Nothing to report: default {default}, latest release {latest}.")
        return
    if (release := download(latest)) is None:
        return
    binary = Path(directory, "actionlint")
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(release[0])) as archive:
        binary.write_bytes(archive.extractfile("actionlint").read())
    binary.chmod(0o755)
    set_output("version", latest)


def lint(directory: str) -> None:
    """Set findings to the number of findings, or to nothing if the release could not lint."""
    # The release could read this process's environment as well as its own.
    if os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"):
        raise SystemExit("::error title=actionlint::lint runs an unreviewed release and must not hold a token")
    settings = yaml.safe_load(Path(CALLER).read_text(encoding="utf-8"))["jobs"]["validate"]["with"]
    files = [f for pattern in settings["lint-paths"].split() for f in sorted(glob.glob(pattern))]
    ignore = [arg for pattern in settings.get("ignore-patterns", "").splitlines() if pattern
              for arg in ("-ignore", pattern)]
    severity = module_inputs()["shellcheck-severity"]["default"]
    findings = ""
    with tempfile.TemporaryDirectory() as home:
        env = {"PATH": os.environ["PATH"], "HOME": home, "SHELLCHECK_OPTS": f"--severity={severity}"}
        try:
            result = subprocess.run([str(Path(directory, "actionlint").resolve()), "-oneline", *ignore, *files],
                                    stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                                    errors="replace", env=env, timeout=480)
            text = result.stdout + result.stderr
            if result.returncode in (0, 1):
                findings = str(len(result.stdout.splitlines()))
            verdict = f"exit code {result.returncode}"
        except (OSError, subprocess.TimeoutExpired) as error:
            text, verdict = "", type(error).__name__
    # Its output is only shown: the runner must not take a line of it as a command.
    token = secrets.token_hex(16)
    print(f"::stop-commands::{token}\n{text}\n::{token}::")
    print(f"{verdict}, {findings or 'no usable'} finding(s) in {len(files)} files")
    set_output("findings", findings)


def report() -> None:
    # Both come from a job that ran an unreviewed release, so neither is trusted.
    version, findings = os.environ.get("VERSION", ""), os.environ.get("FINDINGS", "")
    if parse(version) is None:
        raise SystemExit("::error title=actionlint::VERSION is not a version like 1.7.12")
    if findings and not FINDINGS.fullmatch(findings):
        raise SystemExit("::error title=actionlint::FINDINGS is not a number")

    default, latest = default_version(), latest_release()
    if version != latest:
        print("::warning title=actionlint::The linted release is not the latest one. The next run reports that.")
        return
    # The issues API, not the search: a search index can lag behind and cause duplicates.
    lines = gh("api", "--paginate", "-X", "GET", "repos/{owner}/{repo}/issues", "-f", "state=all",
               "-f", "creator=github-actions[bot]", "-f", "per_page=100",
               "--jq", ".[] | {number, state, title, body} | tojson").splitlines()
    issues = [json.loads(line) for line in lines]
    action, number = decide(default, latest, issues)
    if action == "none":
        print(f"Nothing to report: default {default}, latest release {latest}.")
        return
    if (release := download(latest)) is None:
        return

    result = (f"{int(findings)} finding(s) in this repository" if findings
              else "it could not lint this repository")
    # The workflow's page, not this run's: a link that changes would edit the issue every week.
    runs_url = "{GITHUB_SERVER_URL}/{GITHUB_REPOSITORY}/actions/workflows/actionlint-update.yml".format_map(os.environ)
    title = f"actionlint {latest} is available (validation default: {default})"
    body = "\n".join([
        f"<!-- actionlint-update: {latest} -->",
        f"`{MODULE}` installs actionlint {default} by default. The latest release is "
        f"[{latest}](https://github.com/{UPSTREAM}/releases/tag/v{latest}).",
        "",
        f"- sha256 of `actionlint_{latest}_linux_amd64.tar.gz`: `{release[1]}`",
        f"- Result with the settings of `{CALLER}`: {result} ([runs]({runs_url}))",
        "",
        "To update: fix what it reports, then raise the default of `actionlint-version` and add the "
        "checksum to the install step in one commit. Closing this issue skips this release.",
    ]) + "\n"
    path, method = "repos/{owner}/{repo}/issues", "POST"
    if action == "update":
        issue = next(i for i in issues if i["number"] == number)
        if issue["title"] == title and issue["body"].split() == body.split():
            print(f"Issue #{number} is up to date.")
            return
        path, method = f"{path}/{number}", "PATCH"
    print(gh("api", "-X", method, path, "--input", "-", "--jq", ".html_url",
             stdin=json.dumps({"title": title, "body": body})))


COMMANDS = {"fetch": fetch, "lint": lint, "report": report}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        raise SystemExit(f"usage: actionlint_update.py {'|'.join(COMMANDS)} [DIR]")
    COMMANDS[sys.argv[1]](*sys.argv[2:])
