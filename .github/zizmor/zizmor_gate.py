"""Installs zizmor, audits the workflows of a repository with it and decides whether to fail.

modules-zizmor-scan.yml runs both commands with python3 -I, from the root of the
repository to audit:

  install   Downloads the release named in release.json and runs nothing of it unless
            its checksum matches. Also gets PyYAML if the runner has none.
  scan      Puts the repository's own configuration over policy.yml, runs zizmor and
            writes annotations, the step summary, the outputs and the report files.

Settings of scan, all from the environment: INPUT_FAIL_ON, INPUT_MIN_CONFIDENCE,
INPUT_PATHS, INPUT_CONFIG, INPUT_ONLINE_AUDITS, INPUT_FAIL_ON_INCOMPLETE, INPUT_PERSONA, GH_TOKEN.

A run that could not audit everything it was asked to must never look like a clean one:
every such case ends with exit code 1, also with INPUT_FAIL_ON=never. The one exception are
the online checks, because they depend on GitHub's API and on what the token may read: if they
fail, the status is "incomplete" and not "passed", and INPUT_FAIL_ON_INCOMPLETE decides.

What a finding says comes in part from the audited repository: file names, action names,
pieces of a script. In a pull request that is text of a stranger. It is escaped before it
reaches the log (escape_command, print_verbatim) or the summary (md).
"""
from __future__ import annotations

import glob
import hashlib
import io
import json
import os
import platform
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

HERE = Path(__file__).resolve().parent
# Outside of the checkout, so that nothing of it can be audited or committed.
WORK = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir(), "zizmor-gate")
ZIZMOR = WORK / "bin" / "zizmor"
PACKAGES = WORK / "python"
REPORT = WORK / "report"

try:
    import yaml
except ImportError:
    # -I hides the user's site-packages, so install puts PyYAML into a directory of its own.
    sys.path.append(str(PACKAGES))
    try:
        import yaml
    except ImportError:
        yaml = None

SEVERITIES = ("informational", "low", "medium", "high")
CONFIDENCES = ("low", "medium", "high")
PERSONAS = ("regular", "pedantic", "auditor")
OWN_CONFIGS = (".github/zizmor.yml", ".github/zizmor.yaml", "zizmor.yml", "zizmor.yaml")
RETRY_WAITS = (5, 15)
TIMEOUT = 300
MAX_ROWS = 50
MAX_DEVIATIONS = 200
MAX_ENTRIES = 20  # GitHub shows no summary above 1 MiB, and the exceptions must stay visible


class GateError(Exception):
    """The audit did not happen as asked. The message is for the user."""


class ZizmorFailed(GateError):
    """zizmor itself ended with an error."""


class Finding(NamedTuple):
    rule: str
    severity: str
    confidence: str
    path: str
    line: int
    column: int
    message: str
    url: str


# --- Output --------------------------------------------------------------------------


def escape_command(text: str, is_property: bool = False) -> str:
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if is_property else text


def annotate(level: str, message: str, **properties: object) -> None:
    listed = ",".join(f"{name}={escape_command(str(value), True)}" for name, value in properties.items())
    print(f"::{level} {listed}::{escape_command(message)}")


def print_verbatim(title: str, text: str) -> None:
    """Text that may contain anything: between the two tokens the runner obeys no command."""
    token = secrets.token_hex(16)
    print(f"::group::{title}\n::stop-commands::{token}\n{text.rstrip()}\n::{token}::\n::endgroup::")


def md(text: str, limit: int = 200) -> str:
    """Text for a table cell or a list item. As character references it has no Markdown or HTML meaning."""
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[:limit - 1] + "…"
    return re.sub(r"[^A-Za-z0-9 /…-]", lambda match: f"&#{ord(match[0])};", text)


def append(variable: str, text: str) -> None:
    if path := os.environ.get(variable):
        with open(path, "a", encoding="utf-8") as file:
            file.write(text)


# --- install -------------------------------------------------------------------------


def release() -> Dict:
    return json.loads((HERE / "release.json").read_text(encoding="utf-8"))


def fetch(url: str) -> bytes:
    for attempt, wait in enumerate((*RETRY_WAITS, None), start=1):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except Exception as error:  # noqa: BLE001 - also http.client errors when a download breaks off
            print(f"Attempt {attempt}: {type(error).__name__}: {error}")
            if wait is not None:
                time.sleep(wait)
    raise GateError(f"Could not download {url}")


def install() -> int:
    wanted = release()
    machine = {"amd64": "x86_64", "arm64": "aarch64"}.get(platform.machine().lower(), platform.machine().lower())
    if platform.system() != "Linux" or machine not in wanted["sha256"]:
        raise GateError(f"This check needs a Linux runner with {' or '.join(wanted['sha256'])}, "
                        f"not {platform.system()} {machine}. Set the input runs-on.")
    url = (f"https://github.com/zizmorcore/zizmor/releases/download/v{wanted['version']}/"
           f"zizmor-{machine}-unknown-linux-gnu.tar.gz")
    print(f"Downloading {url}")
    data = fetch(url)
    if (actual := hashlib.sha256(data).hexdigest()) != wanted["sha256"][machine]:
        raise GateError(f"Checksum mismatch for {url}: expected {wanted['sha256'][machine]}, got {actual}")
    ZIZMOR.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        ZIZMOR.write_bytes(archive.extractfile("zizmor").read())
    ZIZMOR.chmod(0o755)

    if yaml is None:
        print("PyYAML is not available, installing it for this run")
        # -I, or a pip.py in the audited repository would run instead of pip
        result = subprocess.run([sys.executable, "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                                 "--target", str(PACKAGES), "pyyaml"], timeout=300)
        if result.returncode:
            raise GateError("PyYAML is required and could not be installed. Install it on the runner "
                            "(apt-get install python3-yaml).")
    print(f"Installed zizmor {wanted['version']}")
    return 0


# --- Configuration -------------------------------------------------------------------


def load_rules(path: Path) -> Dict:
    """The mapping below rules:. What is inside of a rule is checked by zizmor."""
    if yaml is None:
        raise GateError("PyYAML is missing. Run the command install first.")
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise GateError(f"Could not read {path}: {error}") from None
    document = {} if document is None else document
    if not isinstance(document, dict) or set(document) - {"rules"}:
        raise GateError(f"{path} must have the key rules: and no other")
    rules = document.get("rules") or {}
    if not isinstance(rules, dict):
        raise GateError(f"{path}: rules: must be a mapping of rule names")
    for name, settings in rules.items():
        if settings is not None and not isinstance(settings, dict):
            raise GateError(f"{path}: rules.{name} must be a mapping")
        if not isinstance((settings or {}).get("ignore", []), list):
            raise GateError(f"{path}: rules.{name}.ignore must be a list")
    return {str(name): settings or {} for name, settings in rules.items()}


def find_own_config(given: str) -> Optional[Path]:
    if given:
        if not Path(given).is_file():
            raise GateError(f"The input config names {given}, but this file does not exist")
        return Path(given)
    return next((Path(name) for name in OWN_CONFIGS if Path(name).is_file()), None)


def merge(central: Dict, own: Dict) -> Dict:
    """own over central: mappings are merged, ignore lists joined, everything else replaced."""
    result = dict(central)
    for key, value in own.items():
        old = result.get(key)
        if value is None:  # a key without a value changes nothing, so deviations() need not show it
            continue
        if isinstance(old, dict) and isinstance(value, dict):
            result[key] = merge(old, value)
        elif key == "ignore" and isinstance(old, list):
            result[key] = old + [entry for entry in value if entry not in old]
        else:
            result[key] = value
    return result


def leaves(settings: Dict, path: Tuple[str, ...] = ()) -> Iterator[Tuple[Tuple[str, ...], object]]:
    for key, value in settings.items():
        if isinstance(value, dict):
            yield from leaves(value, (*path, str(key)))
        elif value is not None:
            yield (*path, str(key)), value


def deviations(central: Dict, own: Dict) -> List[str]:
    """One line for each thing the repository does differently, as Markdown."""
    lines = []
    for rule, settings in own.items():
        standard = dict(leaves(central.get(rule, {})))
        for path, value in leaves(settings):
            old = standard.get(path)
            if value == old or (path == ("disable",) and not value and not old):
                continue
            if path == ("disable",):
                what = "switched off" if value else "switched on, the central rules have it off"
            elif path == ("ignore",):
                entries = [str(entry) for entry in value if entry not in (old or [])]
                if not entries:
                    continue
                what = "ignored in " + ", ".join(md(entry) for entry in entries[:MAX_ENTRIES])
                if len(entries) > MAX_ENTRIES:
                    what += f" and {len(entries) - MAX_ENTRIES} more, see the configuration in the report"
            else:
                what = f"{md('.'.join(path))} set to {md(json.dumps(value, default=str))}"
                what += "" if old is None else f" instead of {md(json.dumps(old, default=str))}"
            lines.append(f"{md(rule)}: {what}")
    return lines


def write_config(own_path: Optional[Path], target: Path) -> List[str]:
    """The central rules with those of the repository over them. Returns the deviations."""
    central, own = load_rules(HERE / "policy.yml"), load_rules(own_path) if own_path else {}
    # JSON is YAML, and it cannot be read in two ways.
    target.write_text(json.dumps({"rules": merge(central, own)}, indent=2, default=str) + "\n", encoding="utf-8")
    return deviations(central, own)


# --- scan ----------------------------------------------------------------------------


def setting(name: str, default: str, allowed: Tuple[str, ...]) -> str:
    value = os.environ.get(name) or default
    if value not in allowed:
        raise GateError(f"The input {name[6:].lower().replace('_', '-')} is {value!r}. Allowed: {', '.join(allowed)}")
    return value


def find(pattern: str) -> List[str]:
    # Both, because a file may be named like the pattern and must not hide the others.
    matches = {pattern} if os.path.lexists(pattern) else set()
    # Without include_hidden, ** leaves out .github. Python before 3.11 cannot do that.
    hidden = {"include_hidden": True} if sys.version_info >= (3, 11) else {}
    matches.update(glob.glob(pattern, recursive=True, **hidden))
    return sorted(match for match in map(os.path.normpath, matches) if ".git" not in match.split(os.sep))


def has_inputs(directory: str) -> bool:
    """Whether zizmor would find anything below it. It does not say so for a directory next to others."""
    return ".github" in Path(directory).resolve().parts or any(
        ".github" in folders or {"action.yml", "action.yaml"} & set(files) for _, folders, files in os.walk(directory))


def expand(patterns: str) -> List[str]:
    paths = []
    for pattern in filter(None, map(str.strip, patterns.splitlines())):
        matches = find(pattern)
        if not matches:
            raise GateError(f"The input paths contains {pattern}, but nothing matches it")
        if all(match != "." and os.path.isdir(match) and not has_inputs(match) for match in matches):
            raise GateError(f"The input paths contains {pattern}, but there is no workflow or action to audit in it. "
                            "Below a directory zizmor only looks at .github and action.yml; name other files with a "
                            "pattern like examples/*.yml")
        # With "./" zizmor takes no path for an option or for the name of a repository on GitHub
        paths += [match if match == "." else os.path.join(".", match) for match in matches]
    if not paths:
        raise GateError("The input paths is empty")
    return list(dict.fromkeys(paths))


def command(zizmor: Path, paths: List[str], config: Path, persona: str, is_online: bool) -> List[str]:
    """Also for tools/linter_update.py, so that a new release is tried exactly as it will run."""
    # Without --strict-collection a file with a syntax error is skipped, and the run looks clean.
    # Without --collect=all so is a file that .gitignore names but that is committed: GitHub runs it.
    return [str(zizmor), "--format=json-v1", "--no-exit-codes", "--strict-collection", "--collect=all",
            "--no-progress", "--color=never", f"--persona={persona}", f"--config={config}",
            *([] if is_online else ["--offline"]), "--", *paths]


def run_zizmor(paths: List[str], config: Path, persona: str, token: str,
               audited: Optional[List[str]] = None) -> Optional[str]:
    """zizmor's JSON, or None if there was nothing to audit. Without a token it runs offline.

    audited receives the files that zizmor names as done."""
    # A runner could have settings for zizmor or another token in its environment.
    env = {name: value for name, value in os.environ.items()
           if not name.startswith(("ZIZMOR_", "GH_")) and name != "GITHUB_TOKEN"}
    if token:
        env["GH_TOKEN"] = token
    try:
        result = subprocess.run(command(ZIZMOR, paths, config, persona, is_online=bool(token)),
                                stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                                env=env, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ZizmorFailed(f"zizmor did not finish within {TIMEOUT} seconds") from None
    except OSError as error:
        raise GateError(f"Could not start zizmor: {error}. Run the command install first.") from None
    print_verbatim(f"zizmor {'online' if token else 'offline'}, exit code {result.returncode}", result.stderr)
    if audited is not None:
        audited += re.findall(r"(?m)^ INFO audit: .* completed (\S.*)$", result.stderr)
    if result.returncode == 3:
        return None
    if result.returncode:
        cause = [line.strip() for line in result.stderr.splitlines()
                 if line.strip() and not line.startswith((" INFO", " WARN", "fatal: no audit"))]
        # The path of the merged file tells nobody where to look
        raise ZizmorFailed("\n".join(["zizmor could not finish the audit.", *cause[-12:]]).replace(
            str(config), "the central rules merged with the own configuration of this repository"))
    return result.stdout


def one_by_one(files: List[str], offline: str, config: Path, persona: str, token: str) -> Tuple[str, List[str]]:
    """(the offline result and what the online checks add, the files they do not work for)"""
    entries, failed = json.loads(offline), []
    for file in files:
        try:
            entries += json.loads(run_zizmor([file], config, persona, token) or "[]")
        except ZizmorFailed:
            failed.append(file)
    # Most findings are in both results. parse() removes them, and the report should not have them twice either.
    return json.dumps(list({json.dumps(entry, sort_keys=True): entry for entry in entries}.values())), failed


def run_with_fallback(paths: List[str], config: Path, persona: str, token: str,
                      is_strict: bool = False) -> Tuple[Optional[str], List[str]]:
    """(zizmor's JSON or None, the files that the online checks are missing for; "all files" if for every one)"""
    try:
        return run_zizmor(paths, config, persona, token), []
    except ZizmorFailed as error:
        if not token:
            raise
        print("The run with online checks failed.")
        online_error = error
    # First without the network: a broken workflow fails here as well, and then waiting is pointless.
    files: List[str] = []
    offline = run_zizmor(paths, config, persona, "", files)
    missing = ["all files"]
    # Typically an action in another private repository. That does not change by waiting, but it
    # must not cost the other files their online checks.
    if "you have no access" in str(online_error):
        if offline and files:
            offline, missing = one_by_one(files, offline, config, persona, token)
    else:
        for wait in RETRY_WAITS:
            time.sleep(wait)
            try:
                return run_zizmor(paths, config, persona, token), []
            except ZizmorFailed as error:
                online_error = error
    if missing:
        annotate("error" if is_strict else "warning", "The checks that need the GitHub API failed and are missing in this result for "
                            f"{', '.join(missing)}. All others ran.\n{online_error}", title="zizmor")
    return offline, missing


def parse(output: str) -> List[Finding]:
    """The findings, most severe first. Whatever does not look as expected is an error, never 'nothing found'."""
    findings = []
    try:
        for entry in json.loads(output):
            locations = entry["locations"]
            place = next((one for one in locations if one["symbolic"]["kind"] == "Primary"), locations[0])
            start = place["concrete"]["location"]["start_point"]
            rating = entry["determinations"]
            finding = Finding(
                rule=entry["ident"], severity=rating["severity"].lower(), confidence=rating["confidence"].lower(),
                path=os.path.normpath(place["symbolic"]["key"]["Local"]["verbatim_path"]).replace(os.sep, "/"),
                line=start["row"] + 1, column=start["column"] + 1,
                message=f"{entry['desc']}: {place['symbolic']['annotation']}", url=entry["url"])
            SEVERITIES.index(finding.severity), CONFIDENCES.index(finding.confidence)
            findings.append(finding)
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise GateError(f"Could not read the output of zizmor: {type(error).__name__}: {error}") from None
    # A file that two of the paths contain is audited twice.
    return sorted(dict.fromkeys(findings), key=lambda finding: (
        -SEVERITIES.index(finding.severity), -CONFIDENCES.index(finding.confidence), finding))


def is_blocking(finding: Finding, fail_on: str, min_confidence: str) -> bool:
    return (fail_on != "never" and SEVERITIES.index(finding.severity) >= SEVERITIES.index(fail_on)
            and CONFIDENCES.index(finding.confidence) >= CONFIDENCES.index(min_confidence))


def sarif(findings: List[Finding], version: str) -> Dict:
    """For GitHub code scanning. From the same findings, so that it cannot say anything else than this run."""
    score = {"high": "8.0", "medium": "5.0", "low": "3.0", "informational": "0.0"}
    level = {"high": "error", "medium": "warning", "low": "warning", "informational": "note"}
    rules: Dict[str, Dict] = {}
    for finding in findings:
        # Sorted by severity, so the first one of a rule is its worst.
        rules.setdefault(finding.rule, {
            "id": finding.rule, "name": finding.rule, "helpUri": finding.url,
            "shortDescription": {"text": finding.message.split(": ")[0]},
            "help": {"text": finding.url},
            "properties": {"tags": ["security"], "security-severity": score[finding.severity]}})
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "zizmor", "version": version, "informationUri": "https://docs.zizmor.sh",
                                "rules": list(rules.values())}},
            "results": [{
                "ruleId": finding.rule, "level": level[finding.severity], "message": {"text": finding.message},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": urllib.request.pathname2url(finding.path)},
                    "region": {"startLine": finding.line, "startColumn": finding.column}}}],
            } for finding in findings]}]}


def summary(findings: List[Finding], blocking: List[Finding], is_empty: bool, missing: List[str], facts: List[str],
            config: Optional[Path], differences: List[str]) -> str:
    verdict = (f"❌ {len(blocking)} blocking finding(s)" if blocking
               else "⚠️ Findings, none of them blocks" if findings
               else "ℹ️ Nothing to audit: no workflow, action or Dependabot configuration in this repository"
               if is_empty else "⚠️ No findings, but the scan is not complete" if missing else "✅ No findings")
    lines = ["## 🔒 Workflow Security", "", f"**{verdict}**", "", " · ".join(facts), ""]
    if missing:
        lines += ["The checks that need the GitHub API failed. They are missing for: "
                  + ", ".join(md(file) for file in missing[:MAX_ENTRIES])
                  + (f" and {len(missing) - MAX_ENTRIES} more" if len(missing) > MAX_ENTRIES else ""), ""]
    if findings:
        lines += ["| Severity | Findings | Blocking |", "| --- | ---: | ---: |"]
        lines += [f"| {severity} | {sum(one.severity == severity for one in findings)} "
                  f"| {sum(one.severity == severity for one in blocking)} |" for severity in reversed(SEVERITIES)]
        lines += ["", "| Blocks | Severity | Confidence | Rule | Where | What |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for one in findings[:MAX_ROWS]:
            is_link = re.fullmatch(r"https://docs\.zizmor\.sh/[A-Za-z0-9/#_.-]*", one.url)
            rule = f"[{md(one.rule)}]({one.url})" if is_link else md(one.rule)
            lines.append(f"| {'yes' if one in blocking else 'no'} | {one.severity} | {one.confidence} | {rule} "
                         f"| {md(one.path)}:{one.line} | {md(one.message)} |")
        if len(findings) > MAX_ROWS:
            lines += ["", f"{len(findings) - MAX_ROWS} more are in the report of this run (artifact)."]
        lines += ["", "**What to do with a finding**", "",
                  "1. Fix it. The link of the rule says how.",
                  "2. If this one place is right as it is, say why at the end of the line: "
                  "`# zizmor: ignore[rule] reason`",
                  "3. If a whole file or rule does not fit this repository, add it to `.github/zizmor.yml`."]
    if differences:
        lines += ["", f"**Exceptions and other changes of this repository** ({md(str(config))})", ""]
        lines += [f"- {line}" for line in differences[:MAX_DEVIATIONS]]
        if len(differences) > MAX_DEVIATIONS:
            lines.append(f"- {len(differences) - MAX_DEVIATIONS} more, see the configuration in the report")
    return "\n".join(lines) + "\n\n"


def scan() -> int:
    fail_on = setting("INPUT_FAIL_ON", "high", ("never", *SEVERITIES))
    min_confidence = setting("INPUT_MIN_CONFIDENCE", "medium", CONFIDENCES)
    persona = setting("INPUT_PERSONA", "regular", PERSONAS)
    is_online = setting("INPUT_ONLINE_AUDITS", "true", ("true", "false")) == "true"
    is_strict = setting("INPUT_FAIL_ON_INCOMPLETE", "false", ("true", "false")) == "true"
    token = os.environ.get("GH_TOKEN", "") if is_online else ""
    if is_online and not token:
        raise GateError("online-audits needs a token in GH_TOKEN")
    paths = expand(os.environ.get("INPUT_PATHS", "."))

    own_path = find_own_config(os.environ.get("INPUT_CONFIG", ""))
    REPORT.mkdir(parents=True, exist_ok=True)
    config = REPORT / "config.yml"
    differences = write_config(own_path, config)

    output, missing = run_with_fallback(paths, config, persona, token, is_strict)
    is_empty = output is None
    if output is None:
        if paths != ["."]:
            raise GateError("zizmor found no workflow, action or Dependabot configuration in the input paths. "
                            "Below a directory it only looks at .github; name other files with a pattern like "
                            "examples/*.yml")
        annotate("notice", "This repository has no workflow, action or Dependabot configuration, so nothing was "
                           "audited.", title="zizmor")
        output = "[]"
    findings = parse(output)
    blocking = [one for one in findings if is_blocking(one, fail_on, min_confidence)]
    is_stopped = bool(missing) and is_strict
    status = "blocked" if blocking else "incomplete" if missing else "findings" if findings else "passed"

    # GitHub shows ten annotations of each level per step, so what blocks comes first.
    levels = {"high": "warning", "medium": "warning", "low": "notice", "informational": "notice"}
    others = [one for one in findings if not is_blocking(one, fail_on, min_confidence)]
    for level, one in [("error", one) for one in blocking] + [(levels[one.severity], one) for one in others]:
        annotate(level, f"{one.message}\n{one.severity} severity, {one.confidence} confidence. {one.url}",
                 file=one.path, line=one.line, col=one.column, title=f"zizmor {one.rule}")

    version = release()["version"]
    (REPORT / "zizmor.json").write_text(output, encoding="utf-8")
    (REPORT / "zizmor.sarif").write_text(json.dumps(sarif(findings, version), indent=2), encoding="utf-8")
    limit = ("nothing blocks" if fail_on == "never"
             else f"blocks from severity {fail_on} with confidence {min_confidence} or higher")
    network = "incomplete" if missing else "on" if token else "off"
    facts = [f"zizmor {version}", limit, f"persona {persona}", f"online checks: {network}"]
    append("GITHUB_STEP_SUMMARY", summary(findings, blocking, is_empty, missing, facts, own_path, differences))
    counts = {severity: sum(one.severity == severity for one in findings) for severity in SEVERITIES}
    outputs = {"status": status, "findings": len(findings), "blocking": len(blocking), **counts}
    append("GITHUB_OUTPUT", "".join(f"{name}={value}\n" for name, value in outputs.items()))
    print(", ".join(f"{name}: {value}" for name, value in outputs.items()))
    return 1 if blocking or is_stopped else 0


COMMANDS = {"install": install, "scan": scan}


def main(arguments: List[str]) -> int:
    if len(arguments) != 1 or arguments[0] not in COMMANDS:
        print(f"usage: zizmor_gate.py {'|'.join(COMMANDS)}", file=sys.stderr)
        return 2
    try:
        return COMMANDS[arguments[0]]()
    except GateError as error:
        annotate("error", str(error), title="zizmor")
        return 1


if __name__ == "__main__":
    # A self-hosted runner may have no UTF-8 locale, and -I ignores PYTHONUTF8.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
