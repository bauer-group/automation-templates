#!/usr/bin/env python3
"""Check the relative links and #anchors of the tracked markdown files.

Most of this repository is documentation that points at other files of it:
workflow guides, action READMEs, the examples, the generated README.MD. A
renamed or moved file, a reworded heading, or a link whose case only Windows
and macOS forgive leaves a link that GitHub renders as a 404 or as a jump to
nowhere - and nothing turned red.

Every tracked *.md / *.MD file (git ls-files) is read, the generated
README.MD, CHANGELOG.MD and SECURITY.MD included, and each relative link is
resolved the way GitHub resolves it:

  * inline links and images [text](target), ![alt](target), also nested
    (a badge image inside a link), reference definitions [label]: target,
    and href/src of HTML <a>, <img>, <source> and <link> tags
  * a target is relative to the file; a leading / starts at the repository
    root. docs/README.template.MD and docs/SECURITY.template.MD are rendered
    to README.MD and SECURITY.MD in the root, so their targets start there
  * the file or folder must be tracked, with the exact case (git ls-files;
    the working tree is never consulted). A folder counts when it holds a
    tracked file
  * #anchor - in the same file or in another markdown file - must match a
    heading slug as GitHub generates it (lowercase, punctuation and emoji
    dropped, spaces to hyphens, repeated headings suffixed -1, -2, ...) or an
    explicit HTML id= / name=
  * a full reference [text][label] or [label][] needs a [label]: definition

One broken link is no finding: README.MD and SECURITY.MD are generated from
their templates on main, so a pull request that deletes a page and its link in
the template cannot remove it from the generated file. Such a link, broken in
the generated file and gone from the template, is printed as "stale". The
template itself is checked like every other file.

Not checked: http(s), mailto and every other scheme:, //host links, links
inside fenced code blocks, inline code and HTML comments, and links that hold
a template placeholder such as {{REPO_URL}}. There is no network access - an
external link is never fetched.

Exit code 1 when anything is reported, 0 when every link resolves.

Usage:  python tools/check_markdown_links.py [FILE ...]
        (default: every tracked markdown file; FILE is relative to the
        repository root)
"""
from __future__ import annotations

import html
import os
import posixpath
import re
import subprocess
import sys
import unicodedata
import urllib.parse
from typing import Dict, Iterator, List, Optional, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Generated file in the root -> its template (readme-generate, security-generate).
TEMPLATE_OF = {"README.MD": "docs/README.template.MD", "SECURITY.MD": "docs/SECURITY.template.MD"}
ROOT_RENDERED = set(TEMPLATE_OF.values())

# Format characters, yet part of Ruby's \p{Word}: GitHub keeps them in a slug.
JOINERS = ("ZERO WIDTH JOINER", "ZERO WIDTH NON-JOINER")

FENCE_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
FENCE_CLOSE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
# A code span never crosses a blank line (that ends the paragraph).
INLINE_CODE = re.compile(r"(`+)((?:(?!\n[ \t]*\n).)+?)(?<!`)\1(?!`)", re.S)
COMMENT = re.compile(r"<!--.*?-->", re.S)
ESCAPED = re.compile(r"\\[!-/:-@\[-`{-~]")

# Link text may nest brackets two levels deep: [![alt](img)](target).
TEXT = r"(?:[^\[\]]|\[(?:[^\[\]]|\[[^\[\]]*\])*\])*"
INLINE = re.compile(
    r"!?\[(?P<text>" + TEXT + r")\]"
    r"\(\s*(?P<target><[^>\n]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)")
FULL_REF = re.compile(r"(?<![\]\\])!?\[(?P<text>" + TEXT + r")\]\[(?P<label>[^\[\]]*)\]")
REF_DEF = re.compile(r"^ {0,3}\[(?P<label>[^\[\]]+)\]:[ \t]*(?:\n[ \t]*)?(?P<target><[^>\n]*>|\S+)",
                     re.M)
HTML_LINK = re.compile(r"""<(?:a|img|source|link)\b[^>]*?\b(?:href|src)\s*=\s*(["'])(?P<target>.*?)\1""",
                       re.I | re.S)
EXPLICIT = re.compile(r"""<[a-zA-Z][^>]*?(?<![\w-])(?:id|name)\s*=\s*(["'])(?P<id>.*?)\1""")
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
ATX = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(?P<text>.*?))?(?:[ \t]+#+)?[ \t]*$")
SETEXT = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
# Lines that cannot be the paragraph a setext underline turns into a heading.
NOT_PARAGRAPH = re.compile(r"^(?: {4}|\t| {0,3}(?:[>|<]|[*+-][ \t]|\d+[.)][ \t]|#{1,6}(?:[ \t]|$)))")


def in_fence(lines: List[str]) -> Iterator[bool]:
    """For each line: whether it opens, closes or lies inside a fenced code block."""
    fence: Optional[str] = None
    for line in lines:
        if fence:
            close = FENCE_CLOSE.match(line)
            if close and close.group(1)[0] == fence[0] and len(close.group(1)) >= len(fence):
                fence = None
            yield True
            continue
        opened = FENCE_OPEN.match(line)
        # The info string of a backtick fence cannot hold a backtick: ```x``` is inline code.
        if opened and not (opened.group(1)[0] == "`" and "`" in opened.group(2)):
            fence = opened.group(1)
            yield True
            continue
        yield False


def _blank(match: "re.Match[str]") -> str:
    """The match with every character but newlines replaced by a space."""
    return re.sub(r"[^\n]", " ", match.group(0))


def strip_code(text: str) -> str:
    """Blank fenced code, inline code, HTML comments and escaped characters.

    The line structure is kept, so an offset into the result gives the line in
    the original file.
    """
    lines = text.split("\n")
    text = "\n".join("" if code else line for line, code in zip(lines, in_fence(lines)))
    text = INLINE_CODE.sub(_blank, text)
    text = COMMENT.sub(_blank, text)
    return ESCAPED.sub(_blank, text)


def heading_text(raw: str) -> str:
    """The text GitHub renders for the markdown source of a heading."""
    kept: List[str] = []

    def keep(value: str) -> str:
        kept.append(value)
        return f"\0{len(kept) - 1}\0"

    s = raw.strip()
    # Code spans and backslash escapes are literal: protect them from the rules below.
    s = re.sub(r"(`+)(.+?)(?<!`)\1(?!`)", lambda m: keep(m.group(2)), s)
    s = re.sub(r"\\([!-/:-@\[-`{-~])", lambda m: keep(m.group(1)), s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)|!\[[^\]]*\]\[[^\]]*\]", "", s)    # an image adds no text
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)|\[([^\]]*)\]\[[^\]]*\]",
               lambda m: m.group(1) or m.group(2) or "", s)              # a link adds its text
    s = re.sub(r"<[^>]+>", "", s)                                          # so does an HTML tag
    previous = None
    while previous != s:   # _emphasis_ and __strong__ lose their underscores, snake_case keeps them
        previous = s
        s = re.sub(r"(?<![A-Za-z0-9_])(_{1,2})(?=\S)(.+?)(?<=\S)\1(?![A-Za-z0-9_])", r"\2", s)
    s = html.unescape(s)
    return re.sub(r"\0(\d+)\0", lambda m: kept[int(m.group(1))], s)


def slug(raw: str) -> str:
    """GitHub's anchor for a heading (before the -1, -2 suffix of repeats).

    Lowercase, then drop everything but word characters (letters, marks,
    digits, connector punctuation and the zero-width joiners: Ruby's
    \\p{Word}), hyphens and spaces, then turn each space into a hyphen. Emoji
    are dropped; the variation selector after many of them is a mark and stays,
    and a leading emoji leaves a leading hyphen.
    """
    out = []
    for ch in heading_text(raw).lower():
        cat = unicodedata.category(ch)
        if ch == " ":
            out.append("-")
        elif (ch == "-" or cat[0] in "LM" or cat in ("Nd", "Nl", "Pc")
              or unicodedata.name(ch, "") in JOINERS):
            out.append(ch)
    return "".join(out)


class Repository:
    """The tracked files of a checkout and the anchors of its markdown files."""

    def __init__(self, root: str) -> None:
        self.root = root
        listing = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True)
        self.files: Set[str] = {f for f in listing.stdout.decode("utf-8").split("\0") if f}
        self.dirs: Set[str] = set()
        for path in self.files:
            parts = path.split("/")
            for i in range(1, len(parts)):
                self.dirs.add("/".join(parts[:i]))
        self._lower = {p.lower(): p for p in self.files | self.dirs}
        self._anchors: Dict[str, Set[str]] = {}

    def markdown(self) -> List[str]:
        return sorted(f for f in self.files if f.lower().endswith(".md"))

    def read(self, rel: str) -> str:
        with open(os.path.join(self.root, rel), encoding="utf-8-sig") as fh:
            return fh.read().replace("\r\n", "\n")

    def case_of(self, path: str) -> Optional[str]:
        """The tracked file or folder that differs from path only in case."""
        return self._lower.get(path.lower())

    def anchors(self, rel: str) -> Set[str]:
        """Heading slugs (repeats suffixed) and explicit HTML ids/names of a markdown file."""
        if rel not in self._anchors:
            text = self.read(rel)
            lines = text.split("\n")
            found: Set[str] = set()
            counts: Dict[str, int] = {}
            previous: Optional[str] = None
            for line, code in zip(lines, in_fence(lines)):
                if code:
                    previous = None
                    continue
                heading = None
                atx = ATX.match(line)
                if atx:
                    heading = atx.group("text") or ""
                elif (previous and previous.strip() and SETEXT.match(line)
                      and not NOT_PARAGRAPH.match(previous) and not SETEXT.match(previous)):
                    heading = previous   # === or --- right under a paragraph line
                if heading is None:
                    previous = line
                    continue
                base = slug(heading)
                n = counts.get(base, 0)
                found.add(base if n == 0 else f"{base}-{n}")
                counts[base] = n + 1
                previous = None
            found.update(m.group("id") for m in EXPLICIT.finditer(strip_code(text)))
            self._anchors[rel] = found
        return self._anchors[rel]


def links(clean: str, start: int = 0, end: Optional[int] = None) -> Iterator[Tuple[int, str]]:
    """(offset, target) of every inline link and image in clean[start:end], nested ones too."""
    for m in INLINE.finditer(clean, start, len(clean) if end is None else end):
        yield m.start(), m.group("target")
        yield from links(clean, m.start("text"), m.end("text"))


def normalize(label: str) -> str:
    """A reference label as GitHub matches it: case and runs of whitespace ignored."""
    return " ".join(label.split()).casefold()


def check_target(repo: Repository, rel: str, target: str) -> Optional[str]:
    """Why a relative link target in file rel does not resolve, or None."""
    path, _, fragment = target.partition("#")
    path, _, query = path.partition("?")
    path = urllib.parse.unquote(path)
    fragment = urllib.parse.unquote(fragment)
    if not path:
        if fragment and fragment not in repo.anchors(rel):
            return f"anchor #{fragment} not found in this file"
        return None
    base = "" if rel in ROOT_RENDERED else posixpath.dirname(rel)
    if path.startswith("/"):
        resolved = posixpath.normpath(path.lstrip("/") or ".")
    else:
        resolved = posixpath.normpath(posixpath.join(base, path))
    resolved = "" if resolved == "." else resolved
    if resolved == ".." or resolved.startswith("../"):
        return "points outside the repository"
    if resolved == "" or resolved in repo.dirs:
        return None
    if resolved not in repo.files:
        actual = repo.case_of(resolved)
        if actual:
            return f"no tracked file or folder '{resolved}' - the case differs from '{actual}'"
        return f"no tracked file or folder '{resolved}'"
    # ?plain=1#L12 points at a line of the source view, not at a heading.
    if (fragment and resolved.lower().endswith(".md") and "plain=1" not in query
            and fragment not in repo.anchors(resolved)):
        return f"anchor #{fragment} not found in '{resolved}'"
    return None


def check_file(repo: Repository, rel: str) -> List[Tuple[int, str]]:
    """(line, message) for every link of one markdown file that does not resolve."""
    clean = strip_code(repo.read(rel))

    def line_of(offset: int) -> int:
        return clean.count("\n", 0, offset) + 1

    targets = list(links(clean))
    definitions = set()
    for m in REF_DEF.finditer(clean):
        definitions.add(normalize(m.group("label")))
        targets.append((m.start("target"), m.group("target")))
    targets += [(m.start("target"), m.group("target")) for m in HTML_LINK.finditer(clean)]

    found: List[Tuple[int, str]] = []
    for m in FULL_REF.finditer(clean):
        label = m.group("label") or m.group("text")
        if normalize(label) not in definitions:
            found.append((line_of(m.start()), f"reference [{label}] is not defined in this file"))
    for offset, raw in targets:
        target = raw.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        if not target or SCHEME.match(target) or target.startswith("//") or "{{" in target:
            continue
        problem = check_target(repo, rel, target)
        if problem:
            found.append((line_of(offset), f"broken link '{raw}': {problem}"))
    return sorted(set(found))


def link_targets(repo: Repository, rel: str) -> Set[str]:
    """Every link target written in a markdown file."""
    clean = strip_code(repo.read(rel))
    return ({target for _, target in links(clean)}
            | {m.group("target") for pattern in (REF_DEF, HTML_LINK) for m in pattern.finditer(clean)})


def is_stale(repo: Repository, rel: str, message: str) -> bool:
    """Whether a broken link of a generated file is already gone from its template."""
    template = TEMPLATE_OF.get(rel)
    link = re.match(r"broken link '(.*?)': ", message, re.S)
    return bool(template in repo.files and link and link.group(1) not in link_targets(repo, template))


def check(root: str, files: Optional[List[str]] = None,
          stale: Optional[List[Tuple[str, int, str]]] = None) -> Tuple[int, List[Tuple[str, int, str]]]:
    """The number of files checked, and (file, line, message) for every broken link in them.

    files are relative to root; the default is every tracked markdown file. Links that the next
    generation removes are not returned but added to stale.
    """
    repo = Repository(root)
    files = files or repo.markdown()
    found = []
    for rel in files:
        for line, message in check_file(repo, rel):
            if not is_stale(repo, rel, message):
                found.append((rel, line, message))
            elif stale is not None:
                stale.append((rel, line, message))
    return len(files), found


def main(argv: List[str], root: str = ROOT) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")   # a narrow console must not crash the check
    stale: List[Tuple[str, int, str]] = []
    checked, found = check(root, [f.replace(os.sep, "/") for f in argv], stale)
    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    for rel, line, message in found:
        if annotate:
            escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print(f"::error file={rel},line={line}::{escaped}")
        else:
            print(f"{rel}:{line}: {message}")
    for rel, line, message in stale:
        print(f"{rel}:{line}: stale: {message} (gone from {TEMPLATE_OF[rel]}, the next generation removes it)")
    print(f"{checked} markdown file(s) checked, {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
