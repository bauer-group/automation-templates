"""Report a release of actionlint or zizmor newer than the one the templates use.

Both are pinned with their checksum and callers inherit them, so somebody has to notice
a new release. linter-update.yml runs this weekly, in two jobs for each linter, because
nobody has reviewed a new release yet and it must not run next to a token that can
write:

  LINTER fetch DIR   Without a newer release it does nothing. With one, it downloads that
                     release to DIR and sets the output version. Token: contents: read.
  LINTER lint DIR    Runs that release over this repository with the settings of the
                     workflow that checks it, and sets the output findings. No token.
  LINTER report      In a job of its own that never runs the release: validates VERSION
                     and FINDINGS, takes everything else from GitHub itself, and opens or
                     updates a single issue. Token: issues: write.

A new release never fails the run; a download whose checksum does not match does. The
checksum is the one GitHub computed when the file was uploaded: zizmor publishes none.

fetch and report need the gh CLI (GH_TOKEN; report also GH_REPO), all need PyYAML.
Usage, from the repository root:  python3 -I tools/linter_update.py actionlint|zizmor COMMAND
"""
from __future__ import annotations

import glob
import hashlib
import importlib.util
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
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

import yaml

ACTIONLINT_MODULE = ".github/workflows/modules-validate-workflows.yml"
ACTIONLINT_CALLER = ".github/workflows/workflow-validation.yml"
ZIZMOR_RELEASE = ".github/zizmor/release.json"
ZIZMOR_CALLER = ".github/workflows/workflow-security.yml"
VERSION = re.compile(r"([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})")
FINDINGS = re.compile(r"[0-9]{1,6}")

spec = importlib.util.spec_from_file_location(
    "zizmor_gate", Path(__file__).resolve().parents[1] / ".github" / "zizmor" / "zizmor_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


# --- What differs between the two ----------------------------------------------------


class Linter(NamedTuple):
    upstream: str
    tarballs: Tuple[str, ...]                    # the first one is run here
    current: Callable[[], str]                   # the version in use
    command: Callable[[Path, Path], Tuple[List[str], Dict[str, str]]]   # (binary, empty directory)
    count: Callable[[int, str], Optional[int]]   # (exit code, stdout); None: it could not lint
    in_use: str
    settings: str
    how_to: str
    shown_by: str


def load(path: str) -> Dict:
    # PyYAML reads the key `on` as True.
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def actionlint_inputs() -> Dict:
    return load(ACTIONLINT_MODULE)[True]["workflow_call"]["inputs"]


def actionlint_command(binary: Path, _: Path) -> Tuple[List[str], Dict[str, str]]:
    settings = load(ACTIONLINT_CALLER)["jobs"]["validate"]["with"]
    files = [f for pattern in settings["lint-paths"].split() for f in sorted(glob.glob(pattern))]
    ignore = [arg for pattern in settings.get("ignore-patterns", "").splitlines() if pattern
              for arg in ("-ignore", pattern)]
    severity = actionlint_inputs()["shellcheck-severity"]["default"]
    return [str(binary), "-oneline", *ignore, *files], {"SHELLCHECK_OPTS": f"--severity={severity}"}


def zizmor_command(binary: Path, work: Path) -> Tuple[List[str], Dict[str, str]]:
    settings = load(ZIZMOR_CALLER)["jobs"]["workflow-security"]["with"]
    gate.write_config(gate.find_own_config(""), work / "zizmor.yml")
    return gate.command(binary, gate.expand(settings["paths"]), work / "zizmor.yml", "regular", False), {}


def zizmor_count(code: int, output: str) -> Optional[int]:
    try:
        return len(gate.parse(output)) if code == 0 else None
    except gate.GateError:
        return None


LINTERS = {
    "actionlint": Linter(
        upstream="rhysd/actionlint",
        tarballs=("actionlint_{version}_linux_amd64.tar.gz",),
        current=lambda: actionlint_inputs()["actionlint-version"]["default"],
        command=actionlint_command,
        count=lambda code, output: len(output.splitlines()) if code in (0, 1) else None,
        in_use=f"`{ACTIONLINT_MODULE}` installs actionlint {{current}} by default.",
        settings=f"the settings of `{ACTIONLINT_CALLER}`",
        how_to="raise the default of `actionlint-version` and add the checksum to the install step",
        shown_by="workflow-validation.yml"),
    "zizmor": Linter(
        upstream="zizmorcore/zizmor",
        tarballs=("zizmor-x86_64-unknown-linux-gnu.tar.gz", "zizmor-aarch64-unknown-linux-gnu.tar.gz"),
        current=lambda: json.loads(Path(ZIZMOR_RELEASE).read_text(encoding="utf-8"))["version"],
        command=zizmor_command,
        count=zizmor_count,
        in_use=f"`{ZIZMOR_RELEASE}` names zizmor {{current}} for every repository that uses the scan.",
        settings=f"the settings of `{ZIZMOR_CALLER}`, without the online checks",
        how_to=f"set the version and both checksums in `{ZIZMOR_RELEASE}`",
        shown_by="workflow-security.yml"),
}


# --- What is the same ----------------------------------------------------------------


def gh(*args: str, stdin: Optional[str] = None) -> str:
    return subprocess.run(["gh", *args], input=stdin, check=True, stdout=subprocess.PIPE,
                          encoding="utf-8", timeout=300).stdout


def parse(version: str) -> Optional[Tuple[int, ...]]:
    match = VERSION.fullmatch(version)
    return tuple(int(part) for part in match.groups()) if match else None


def is_newer(latest: str, current: str) -> bool:
    return parse(latest) is not None and parse(latest) > parse(current)


def decide(name: str, current: str, latest: str, issues: List[Dict]) -> Tuple[str, Optional[int]]:
    """("none" | "create" | "update", issue number), from this workflow's own issues."""
    if not is_newer(latest, current):
        return "none", None
    marker = re.compile(rf"<!-- {name}-update: ([0-9.]+) -->")
    reports = [(issue, match[1]) for issue in issues if (match := marker.search(issue["body"] or ""))]
    for issue, _ in reports:
        if issue["state"] == "open":
            return "update", issue["number"]
    # Closed by hand for this very release: the decision stands until the next one.
    if any(version == latest for _, version in reports):
        return "none", None
    return "create", None


def latest_release(name: str) -> Tuple[str, Optional[Dict[str, str]]]:
    """The version and the sha256 of each tarball, or None if one is not uploaded yet."""
    release = json.loads(gh("api", f"repos/{LINTERS[name].upstream}/releases/latest",
                            "--jq", "{tag_name, assets: [.assets[] | {name, digest}]} | tojson"))
    version = release["tag_name"].removeprefix("v")
    known = {asset["name"]: re.fullmatch(r"sha256:([0-9a-f]{64})", asset["digest"] or "")
             for asset in release["assets"]}
    wanted = [tarball.format(version=version) for tarball in LINTERS[name].tarballs]
    if not all(known.get(tarball) for tarball in wanted):
        return version, None
    return version, {tarball: known[tarball][1] for tarball in wanted}


def newer_release(name: str) -> Optional[Tuple[str, Dict[str, str]]]:
    current = LINTERS[name].current()
    latest, digests = latest_release(name)
    if not is_newer(latest, current):
        print(f"Nothing to report: version in use {current}, latest release {latest}.")
        return None
    if digests is None:
        print(f"::warning title={name}::Release {latest} has no Linux tarball or no checksum yet.")
        return None
    return latest, digests


def set_output(name: str, value: str) -> None:
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"{name}={value}\n")


def fetch(name: str, directory: str) -> None:
    if (release := newer_release(name)) is None:
        return
    version, digests = release
    tarball, digest = next(iter(digests.items()))
    with tempfile.TemporaryDirectory() as work:
        gh("release", "download", f"v{version}", "-R", LINTERS[name].upstream, "-D", work, "-p", tarball)
        data = Path(work, tarball).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f"::error title={name}::{tarball} does not match the checksum of its release")
    binary = Path(directory, name)
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        binary.write_bytes(archive.extractfile(name).read())
    binary.chmod(0o755)
    set_output("version", version)


def lint(name: str, directory: str) -> None:
    """Set findings to the number of findings, or to nothing if the release could not lint."""
    # The release could read this process's environment as well as its own.
    if os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"):
        raise SystemExit(f"::error title={name}::lint runs an unreviewed release and must not hold a token")
    findings = ""
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as work:
        command, extra = LINTERS[name].command(Path(directory, name).resolve(), Path(work))
        env = {"PATH": os.environ["PATH"], "HOME": home, **extra}
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                                    errors="replace", env=env, timeout=480)
            text = result.stdout + result.stderr
            if (count := LINTERS[name].count(result.returncode, result.stdout)) is not None:
                findings = str(count)
            verdict = f"exit code {result.returncode}"
        except (OSError, subprocess.TimeoutExpired) as error:
            text, verdict = "", type(error).__name__
    # Its output is only shown: the runner must not take a line of it as a command.
    token = secrets.token_hex(16)
    print(f"::stop-commands::{token}\n{text}\n::{token}::")
    print(f"{verdict}, {findings or 'no usable'} finding(s)")
    set_output("findings", findings)


def report(name: str) -> None:
    # Both come from a job that ran an unreviewed release, so neither is trusted.
    version, findings = os.environ.get("VERSION", ""), os.environ.get("FINDINGS", "")
    if parse(version) is None:
        raise SystemExit(f"::error title={name}::VERSION is not a version like 1.7.12")
    if findings and not FINDINGS.fullmatch(findings):
        raise SystemExit(f"::error title={name}::FINDINGS is not a number")

    if (release := newer_release(name)) is None:
        return
    latest, digests = release
    if version != latest:
        print(f"::warning title={name}::The linted release is not the latest one. The next run reports that.")
        return
    # The issues API, not the search: a search index can lag behind and cause duplicates.
    lines = gh("api", "--paginate", "-X", "GET", "repos/{owner}/{repo}/issues", "-f", "state=all",
               "-f", "creator=github-actions[bot]", "-f", "per_page=100",
               "--jq", ".[] | {number, state, title, body} | tojson").splitlines()
    issues = [json.loads(line) for line in lines]
    linter = LINTERS[name]
    current = linter.current()
    action, number = decide(name, current, latest, issues)
    if action == "none":
        print(f"Nothing to report: the issue for {latest} was closed.")
        return

    result = (f"{int(findings)} finding(s) in this repository" if findings
              else "it could not lint this repository")
    # The workflow's page, not this run's: a link that changes would edit the issue every week.
    runs_url = "{GITHUB_SERVER_URL}/{GITHUB_REPOSITORY}/actions/workflows/linter-update.yml".format_map(os.environ)
    title = f"{name} {latest} is available (version in use: {current})"
    body = "\n".join([
        f"<!-- {name}-update: {latest} -->",
        f"{linter.in_use.format(current=current)} The latest release is "
        f"[{latest}](https://github.com/{linter.upstream}/releases/tag/v{latest}).",
        "",
        *(f"- sha256 of `{tarball}`: `{digest}`" for tarball, digest in digests.items()),
        f"- Result with {linter.settings}: {result} ([runs]({runs_url}))",
        "",
        f"To update: on a branch, {linter.how_to} in one commit. The run of `{linter.shown_by}` in the pull "
        "request then lists what to fix. Close this issue with the merge; closing it without an update skips "
        "this release.",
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
    if len(sys.argv) < 3 or sys.argv[1] not in LINTERS or sys.argv[2] not in COMMANDS:
        raise SystemExit(f"usage: linter_update.py {'|'.join(LINTERS)} {'|'.join(COMMANDS)} [DIR]")
    COMMANDS[sys.argv[2]](sys.argv[1], *sys.argv[3:])
