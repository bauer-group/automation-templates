"""Tests for check_markdown_links.

Every rule is shown to fire on a link GitHub cannot resolve and to stay quiet
on one it can. Each case builds a throwaway git repository, because the
checker resolves against `git ls-files`, never the working tree. The slugs
expected below were taken from GitHub's own renderer (POST /markdown).

Run:  python tools/tests/test_check_markdown_links.py   (no pytest required)
      pytest tools/tests/                               (also works)
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

import check_markdown_links as cml  # noqa: E402


@contextlib.contextmanager
def repository(tracked: Dict[str, str], untracked: Optional[Dict[str, str]] = None):
    """A temporary git repository: tracked files are added to the index, untracked ones are not."""
    root = tempfile.mkdtemp(prefix="mdlinks-")
    try:
        subprocess.run(["git", "init", "-q", root], check=True, capture_output=True)
        for files in (tracked, untracked or {}):
            for rel, text in files.items():
                path = Path(root, rel)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
            if files is tracked:
                subprocess.run(["git", "-C", root, "-c", "core.autocrlf=false", "add", "-A"],
                               check=True, capture_output=True)
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def findings(tracked: Dict[str, str], untracked: Optional[Dict[str, str]] = None) -> List[str]:
    with repository(tracked, untracked) as root:
        _, found = cml.check(root)
    return [f"{rel}:{line}: {msg}" for rel, line, msg in found]


def expect(found: List[str], *fragments: str) -> None:
    """Exactly one finding per fragment, each containing it."""
    assert len(found) == len(fragments), f"expected {len(fragments)} finding(s), got {found}"
    for fragment in fragments:
        assert any(fragment in f for f in found), f"no finding with {fragment!r} in {found}"


GUIDE = """# Guide

## 🚀 Quick Start

## ⚙️ Configuration

## What's new? (v2.0)

## `runs-on` and [links](../README.md) & more

## Setup

## Setup

## Setup

Overview
========

<a id="custom-id"></a>
<a name="legacy-anchor"></a>
"""


def case_relative_file_links_resolve_and_missing_ones_are_reported():
    found = findings({
        "README.md": "[guide](docs/guide.md) [up](./docs/../README.md) [missing](docs/missing.md)\n",
        "docs/guide.md": "# Guide\n[back](../README.md) [gone](../nope.md)\n",
    })
    expect(found, "README.md:1: broken link 'docs/missing.md': no tracked file or folder 'docs/missing.md'",
           "docs/guide.md:2: broken link '../nope.md': no tracked file or folder 'nope.md'")


def case_existence_is_case_sensitive():
    found = findings({
        "README.md": "[file](docs/Guide.md)\n[folder](Docs/)\n[ok](docs/guide.md)\n",
        "docs/guide.md": "# Guide\n",
    })
    expect(found, "README.md:1: broken link 'docs/Guide.md': no tracked file or folder 'docs/Guide.md' "
                  "- the case differs from 'docs/guide.md'",
           "README.md:2: broken link 'Docs/': no tracked file or folder 'Docs' - the case differs from 'docs'")


def case_a_folder_counts_when_it_holds_a_tracked_file():
    found = findings(
        {"README.md": "[docs](docs/) [docs](docs) [nested](docs/sub) [root](/) [empty](scratch/)\n",
         "docs/sub/page.md": "# Page\n"},
        untracked={"scratch/notes.md": "# Not tracked\n", "local.md": "# Not tracked\n"})
    expect(found, "broken link 'scratch/': no tracked file or folder 'scratch'")


def case_an_untracked_file_does_not_count():
    found = findings({"README.md": "[local](local.md)\n"}, untracked={"local.md": "# Here, not tracked\n"})
    expect(found, "broken link 'local.md': no tracked file or folder 'local.md'")


def case_same_file_anchors():
    found = findings({"README.md": "# Title\n\n## Usage\n\n[ok](#usage) [top](#title) [x](#nope) [](#)\n"})
    expect(found, "README.md:5: broken link '#nope': anchor #nope not found in this file")


def case_anchors_in_other_files():
    found = findings({
        "README.md": "[ok](docs/guide.md#setup) [bad](docs/guide.md#nope) [code](tool.py#L3)\n",
        "docs/guide.md": "# Guide\n\n## Setup\n",
        "tool.py": "print()\n",
    })
    expect(found, "broken link 'docs/guide.md#nope': anchor #nope not found in 'docs/guide.md'")


def case_slugs_match_github():
    # (heading source, slug GitHub generates). A leading emoji leaves a leading
    # hyphen; the variation selector after ⚙ and the joiner inside 👨‍💻 stay.
    table = [
        ("🚀 Quick Start", "-quick-start"),
        ("⚙️ Configuration", "⚙️"[1:] + "-configuration"),
        ("👨‍💻 Developer Setup", "👨‍💻"[1:2] + "-developer-setup"),
        ("1️⃣ First step", "1️⃣-first-step"),
        ("What's new? (v2.0)", "whats-new-v20"),
        ("`runs-on` and [links](x.md) & more", "runs-on-and-links--more"),
        ("Snake_case and _emphasis_ and **bold**", "snake_case-and-emphasis-and-bold"),
        ("Escaped \\_underscore\\_ here", "escaped-_underscore_-here"),
        ("A — B", "a--b"),
        ("Ünïcödé Straße", "ünïcödé-straße"),
        ("Variable `<NAME>_PENDING` im Repository", "variable-name_pending-im-repository"),
    ]
    for heading, expected in table:
        assert cml.slug(heading) == expected, f"{heading!r}: {cml.slug(heading)!r} != {expected!r}"


def case_emoji_punctuation_duplicate_setext_and_html_anchors():
    links = ["#-quick-start", "#" + "⚙️"[1:] + "-configuration", "#whats-new-v20",
             "#runs-on-and-links--more", "#setup", "#setup-1", "#setup-2", "#overview",
             "#custom-id", "#legacy-anchor"]
    ok = " ".join(f"[x](docs/guide.md{a})" for a in links)
    bad = "[a](docs/guide.md#quick-start) [b](docs/guide.md#setup-3) [c](docs/guide.md#Setup)"
    found = findings({"README.md": "# R\n" + ok + "\n" + bad + "\n", "docs/guide.md": GUIDE})
    expect(found, "'docs/guide.md#quick-start': anchor #quick-start not found",
           "'docs/guide.md#setup-3': anchor #setup-3 not found",
           "'docs/guide.md#Setup': anchor #Setup not found")


def case_placeholders_are_skipped():
    found = findings({"docs/README.template.MD":
                      "# {{PROJECT_NAME}}\n[repo]({{REPO_URL}}/issues) [v](docs/{{VERSION}}.md) "
                      "[a](#{{ANCHOR}})\n![b]({{BADGE}})\n"})
    expect(found)


def case_a_generated_file_may_keep_a_link_its_template_dropped():
    stale = []
    tracked = {"README.MD": "[a](docs/kept.md) [b](docs/dropped.md) [c][label]\n",
               "docs/README.template.MD": "[a](docs/kept.md)\n"}
    with repository(tracked) as root:
        _, found = cml.check(root, stale=stale)
    # Broken in both: reported in both. A missing definition is no link to a deleted page.
    expect([f"{rel}:{line}: {msg}" for rel, line, msg in found],
           "README.MD:1: broken link 'docs/kept.md'", "README.MD:1: reference [label] is not defined",
           "docs/README.template.MD:1: broken link 'docs/kept.md'")
    assert [(rel, msg.split(":")[0]) for rel, _, msg in stale] == [("README.MD", "broken link 'docs/dropped.md'")]
    # Without a template nothing regenerates the file, and other files are never stale.
    expect(findings({"README.MD": "[b](docs/dropped.md)\n"}), "docs/dropped.md")
    expect(findings({"docs/README.md": "[b](dropped.md)\n", "docs/README.template.MD": "x\n"}), "dropped.md")


def case_code_and_comments_are_skipped():
    found = findings({"README.md": """# R

```markdown
[fenced](missing-1.md)
```

~~~
[tilde](missing-2.md)
~~~

1. A list item with a fence

    ```yaml
    # [indented](missing-3.md)
    ```

Inline `[code](missing-4.md)` and ``[double](missing-5.md)``.

<!-- [comment](missing-6.md) -->

\\[escaped\\](missing-7.md)

[real](missing-8.md)
"""})
    expect(found, "README.md:23: broken link 'missing-8.md'")


def case_external_links_are_not_checked():
    found = findings({"README.md": "[a](https://example.invalid/x) [b](http://x.invalid) "
                                   "[c](mailto:nobody@example.invalid) [d](//cdn.example.invalid/x.png) "
                                   "[e](ftp://x.invalid) <https://x.invalid>\n"})
    expect(found)


def case_reference_style_links():
    found = findings({
        "README.md": """# R

[guide][g] and [Guide][] and [shortcut] and [missing][m] and [anchor][a] and [nowhere][undefined]
and a plain [bracket] that is no link.

[g]: docs/guide.md
[guide]: <docs/guide.md> "Title"
[shortcut]: docs/guide.md#setup
[m]: docs/missing.md
[a]: docs/guide.md#nope
""",
        "docs/guide.md": "# Guide\n\n## Setup\n",
    })
    expect(found, "README.md:3: reference [undefined] is not defined in this file",
           "README.md:9: broken link 'docs/missing.md': no tracked file or folder",
           "README.md:10: broken link 'docs/guide.md#nope': anchor #nope not found")


def case_images_nested_badges_and_html():
    found = findings({
        "README.md": """# R
![logo](img/logo.png) ![gone](img/gone.png)
[![badge](img/badge.svg)](docs/guide.md) [![gone](img/gone.svg)](docs/guide.md)
<a href="docs/guide.md">ok</a> <a href="docs/none.md">bad</a> <img src="img/none.png" alt="">
""",
        "img/logo.png": "", "img/badge.svg": "", "docs/guide.md": "# Guide\n",
    })
    expect(found, "README.md:2: broken link 'img/gone.png'", "README.md:3: broken link 'img/gone.svg'",
           "README.md:4: broken link 'docs/none.md'", "README.md:4: broken link 'img/none.png'")


def case_root_rendered_templates_resolve_from_the_root():
    found = findings({
        "docs/README.template.MD": "# T\n[c](CONTRIBUTING.md) [d](docs/guide.md) [rel](guide.md) [s](#t)\n",
        "docs/SECURITY.template.MD": "# S\n[readme](README.MD)\n",
        "docs/guide.md": "# Guide\n[c](../CONTRIBUTING.md)\n",
        "CONTRIBUTING.md": "# C\n",
        "README.MD": "# Generated\n[c](CONTRIBUTING.md)\n",
    })
    expect(found, "docs/README.template.MD:2: broken link 'guide.md': no tracked file or folder 'guide.md'")


def case_paths_titles_and_encoding():
    found = findings({
        "README.md": "[a](/docs/my%20file.md) [b](<docs/my file.md>) [c](docs/guide.md \"Title\") "
                     "[d](docs/guide.md?plain=1#L2) [e](../../outside.md)\n",
        "docs/my file.md": "# Spaces\n", "docs/guide.md": "# Guide\n",
    })
    expect(found, "broken link '../../outside.md': points outside the repository")


def case_generated_files_are_checked_too():
    found = findings({"README.MD": "<!-- AUTO-GENERATED -->\n[x](docs/gone.md)\n",
                      "CHANGELOG.MD": "## [1.0.0](https://github.com/o/r/compare/v0...v1)\n",
                      "SECURITY.MD": "[policy](#nope)\n"})
    expect(found, "README.MD:2: broken link 'docs/gone.md'", "SECURITY.MD:1: broken link '#nope'")


def run_main(root: str, github_actions: bool) -> Tuple[int, str]:
    """main() on root with GITHUB_ACTIONS set or unset, whatever the calling environment has."""
    out = io.StringIO()
    old = os.environ.pop("GITHUB_ACTIONS", None)
    if github_actions:
        os.environ["GITHUB_ACTIONS"] = "true"
    try:
        with contextlib.redirect_stdout(out):
            rc = cml.main([], root=root)
    finally:
        os.environ.pop("GITHUB_ACTIONS", None)
        if old is not None:
            os.environ["GITHUB_ACTIONS"] = old
    return rc, out.getvalue()


def case_exit_codes_and_output_format():
    # Outside Actions; the self-test itself runs in Actions, where main() annotates.
    with repository({"README.md": "# R\n\n[bad](missing.md)\n"}) as root:
        rc, out = run_main(root, github_actions=False)
        assert rc == 1, f"exit code {rc} with a finding"
        assert "README.md:3: broken link 'missing.md': no tracked file or folder 'missing.md'" in out, out
        assert "1 markdown file(s) checked, 1 finding(s)" in out, out
    with repository({"README.md": "# R\n\n[ok](#r)\n"}) as root:
        rc, out = run_main(root, github_actions=False)
        assert rc == 0, f"exit code {rc} without findings: {out}"
        assert "0 finding(s)" in out, out


def case_github_annotations():
    with repository({"docs/a.md": "# A\n[bad](b%20c.md)\n"}) as root:
        rc, out = run_main(root, github_actions=True)
        assert rc == 1
        assert "::error file=docs/a.md,line=2::broken link 'b%2520c.md'" in out, out


CASES = [
    ("relative file links resolve; missing ones are reported", case_relative_file_links_resolve_and_missing_ones_are_reported),
    ("existence is checked case-sensitively (file and folder)", case_existence_is_case_sensitive),
    ("a folder link resolves when the folder holds a tracked file", case_a_folder_counts_when_it_holds_a_tracked_file),
    ("an untracked file does not count", case_an_untracked_file_does_not_count),
    ("same-file anchors", case_same_file_anchors),
    ("anchors in other markdown files (not in code files)", case_anchors_in_other_files),
    ("heading slugs match GitHub's renderer", case_slugs_match_github),
    ("emoji, punctuation, duplicate, setext and HTML id/name anchors",
     case_emoji_punctuation_duplicate_setext_and_html_anchors),
    ("links with {{placeholders}} are skipped", case_placeholders_are_skipped),
    ("code fences, inline code, comments and escapes are skipped", case_code_and_comments_are_skipped),
    ("external links are never checked", case_external_links_are_not_checked),
    ("reference-style links and undefined references", case_reference_style_links),
    ("images, nested badge images and HTML href/src", case_images_nested_badges_and_html),
    ("README/SECURITY templates resolve from the root", case_root_rendered_templates_resolve_from_the_root),
    ("root-relative, encoded, titled and outside paths", case_paths_titles_and_encoding),
    ("generated README.MD, CHANGELOG.MD and SECURITY.MD are checked", case_generated_files_are_checked_too),
    ("a generated file may keep a link its template dropped",
     case_a_generated_file_may_keep_a_link_its_template_dropped),
    ("exit code 1 with file:line: message, 0 when clean", case_exit_codes_and_output_format),
    ("GitHub annotations in Actions", case_github_annotations),
]


def main() -> int:
    passed = failed = 0
    print("Testing check_markdown_links\n")
    for desc, fn in CASES:
        try:
            fn()
        except AssertionError as exc:
            print(f"FAIL {desc}\n       {exc}")
            failed += 1
        except Exception as exc:  # pragma: no cover
            print(f"FAIL {desc}\n       unexpected {type(exc).__name__}: {exc}")
            failed += 1
        else:
            print(f"ok   {desc}")
            passed += 1
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


# pytest discovers these too
for _desc, _fn in CASES:
    globals()["test_" + _fn.__name__[len("case_"):]] = _fn

if __name__ == "__main__":
    sys.exit(main())
