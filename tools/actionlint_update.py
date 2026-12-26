"""Report an actionlint release newer than the default of modules-validate-workflows.yml.

The default is pinned with its checksum and callers inherit it, so somebody has to
notice a new release. actionlint-update.yml runs this weekly. Without a newer
release it does nothing. With one, it runs that release over this repository with
the settings of workflow-validation.yml and opens or updates a single issue with
the version, the checksum to pin and the number of findings. A new release never
fails the run; a download whose checksum does not match does.

Needs the gh CLI (GH_TOKEN with issues: write, GH_REPO) and PyYAML.
Usage, from the repository root:  python3 -I tools/actionlint_update.py
"""
from __future__ import annotations

import glob
import hashlib
import io
import json
import os
import re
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


def gh(*args: str, stdin: Optional[str] = None) -> str:
    return subprocess.run(["gh", *args], input=stdin, check=True, stdout=subprocess.PIPE,
                          encoding="utf-8", timeout=300).stdout


def parse(version: str) -> Optional[Tuple[int, ...]]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return tuple(int(part) for part in match.groups()) if match else None


def decide(default: str, latest: str, issues: List[Dict]) -> Tuple[str, Optional[int]]:
    """("none" | "create" | "update", issue number), from this workflow's own issues."""
    if parse(latest) is None or parse(latest) <= parse(default):
        return "none", None
    reports = [(issue, match[1]) for issue in issues if (match := MARKER.search(issue["body"] or ""))]
    for issue, _ in reports:
        if issue["state"] == "open":
            return "update", issue["number"]
    # Closed by hand for this very release: the decision stands until the next one.
    if any(version == latest for _, version in reports):
        return "none", None
    return "create", None


def download(version: str, target: Path) -> Optional[str]:
    """Unpack the release's actionlint to target; its sha256, or None if assets are missing."""
    tarball, checksums = f"actionlint_{version}_linux_amd64.tar.gz", f"actionlint_{version}_checksums.txt"
    names = gh("release", "view", f"v{version}", "-R", UPSTREAM, "--json", "assets",
               "--jq", ".assets[].name").split()
    if tarball not in names or checksums not in names:
        return None
    gh("release", "download", f"v{version}", "-R", UPSTREAM, "-D", str(target.parent),
       "-p", tarball, "-p", checksums)
    data = (target.parent / tarball).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if f"{digest}  {tarball}" not in (target.parent / checksums).read_text(encoding="utf-8").splitlines():
        raise SystemExit(f"::error title=actionlint::{tarball} does not match {checksums} of its release")
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        target.write_bytes(archive.extractfile("actionlint").read())
    target.chmod(0o755)
    return digest


def lint(actionlint: Path) -> str:
    """The result of the new release on this repository, as one line of text."""
    settings = yaml.safe_load(Path(CALLER).read_text(encoding="utf-8"))["jobs"]["validate"]["with"]
    files = [f for pattern in settings["lint-paths"].split() for f in sorted(glob.glob(pattern))]
    ignore = [arg for pattern in settings.get("ignore-patterns", "").splitlines() if pattern
              for arg in ("-ignore", pattern)]
    severity = module_inputs()["shellcheck-severity"]["default"]
    result = subprocess.run([str(actionlint), "-oneline", *ignore, *files], capture_output=True, encoding="utf-8",
                            env={**os.environ, "SHELLCHECK_OPTS": f"--severity={severity}"}, timeout=480)
    print(result.stdout + result.stderr)
    if result.returncode not in (0, 1):
        return f"it could not lint this repository (exit code {result.returncode})"
    return f"{len(result.stdout.splitlines())} finding(s) in {len(files)} files of this repository"


def module_inputs() -> Dict:
    # PyYAML reads the key `on` as True.
    return yaml.safe_load(Path(MODULE).read_text(encoding="utf-8"))[True]["workflow_call"]["inputs"]


def main() -> int:
    default = module_inputs()["actionlint-version"]["default"]
    latest = gh("api", f"repos/{UPSTREAM}/releases/latest", "--jq", ".tag_name").strip().lstrip("v")
    # The issues API, not the search: a search index can lag behind and cause duplicates.
    lines = gh("api", "--paginate", "-X", "GET", "repos/{owner}/{repo}/issues", "-f", "state=all",
               "-f", "creator=github-actions[bot]", "-f", "per_page=100",
               "--jq", ".[] | {number, state, title, body} | tojson").splitlines()
    issues = [json.loads(line) for line in lines]
    action, number = decide(default, latest, issues)
    if action == "none":
        print(f"Nothing to report: default {default}, latest release {latest}.")
        return 0

    with tempfile.TemporaryDirectory() as work:
        digest = download(latest, Path(work, "actionlint"))
        if digest is None:
            print(f"::warning title=actionlint::Release {latest} has no linux_amd64 tarball or checksums yet.")
            return 0
        result = lint(Path(work, "actionlint"))

    title = f"actionlint {latest} is available (validation default: {default})"
    body = "\n".join([
        f"<!-- actionlint-update: {latest} -->",
        f"`{MODULE}` installs actionlint {default} by default. The latest release is "
        f"[{latest}](https://github.com/{UPSTREAM}/releases/tag/v{latest}).",
        "",
        f"- sha256 of `actionlint_{latest}_linux_amd64.tar.gz`: `{digest}`",
        f"- Result with the settings of `{CALLER}`: {result}",
        "",
        "To update: fix what it reports, then raise the default of `actionlint-version` and add the "
        "checksum to the install step in one commit. Closing this issue skips this release.",
    ]) + "\n"
    path, method = "repos/{owner}/{repo}/issues", "POST"
    if action == "update":
        issue = next(i for i in issues if i["number"] == number)
        if issue["title"] == title and issue["body"].split() == body.split():
            print(f"Issue #{number} is up to date.")
            return 0
        path, method = f"{path}/{number}", "PATCH"
    print(gh("api", "-X", method, path, "--input", "-", "--jq", ".html_url",
             stdin=json.dumps({"title": title, "body": body})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
