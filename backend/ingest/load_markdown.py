"""Read Markdown docs: strip front-matter, inline code includes, map file paths to public URLs.

FastAPI docs pull their code examples from docs_src/ with two include syntaxes:
    {* ../../docs_src/path_params/tutorial001.py hl[6:7] *}      (optionally ln[19:21] to select lines)
    {!../../docs_src/templates/templates/item.html!}              (also {!> ...!})
Paths are relative to the mkdocs config dir (docs/en). Without inlining them, the chunks would contain
almost no code and the assistant could not show real examples.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

FRONT_MATTER = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.DOTALL)
STAR_INCLUDE = re.compile(r"\{\*\s*(?P<path>\S+)(?P<opts>[^*]*)\*\}")
BANG_INCLUDE = re.compile(r"\{!>?\s*(?P<path>[^!]+?)\s*!\}")
LN_OPT = re.compile(r"ln\[(?P<ranges>[^\]]+)\]")
TITLE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
ANCHOR = re.compile(r"\s*\{\s*#([\w-]+)\s*\}\s*$")
HTML_STYLE = re.compile(r"<style>.*?</style>", re.DOTALL)

LANG_BY_SUFFIX = {".py": "python", ".js": "javascript", ".ts": "typescript", ".html": "html",
                  ".json": "json", ".toml": "toml", ".sh": "bash", ".yaml": "yaml", ".yml": "yaml"}


@dataclass
class Document:
    doc_path: str  # relative to the source repo, e.g. docs/en/docs/tutorial/path-params.md
    title: str
    url: str
    text: str


def doc_url(rel_to_docs_root: str, base_url: str) -> str:
    """docs/tutorial/path-params.md -> {base}/tutorial/path-params/ ; index.md -> its folder."""
    p = rel_to_docs_root.replace("\\", "/")
    if p.endswith(".md"):
        p = p[:-3]
    if p == "index":
        p = ""
    elif p.endswith("/index"):
        p = p[: -len("index")]
    else:
        p += "/"
    return base_url.rstrip("/") + "/" + p.lstrip("/")


def split_anchor(heading_text: str) -> tuple[str, str | None]:
    """'Path Parameters { #path-parameters }' -> ('Path Parameters', 'path-parameters')."""
    m = ANCHOR.search(heading_text)
    if not m:
        return heading_text.strip(), None
    return heading_text[: m.start()].strip(), m.group(1)


def _select_lines(code: str, ranges: str) -> str:
    lines = code.splitlines()
    picked: list[str] = []
    for part in ranges.split(","):
        part = part.strip()
        if ":" in part:
            a, b = part.split(":", 1)
            picked.extend(lines[int(a) - 1 : int(b)])
        elif part.isdigit():
            picked.append(lines[int(part) - 1])
    return "\n".join(picked)


def _read_include(path: str, mkdocs_dir: Path) -> tuple[str, str] | None:
    target = (mkdocs_dir / path.strip()).resolve()
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8").rstrip("\n"), LANG_BY_SUFFIX.get(target.suffix, "")


def inline_includes(text: str, mkdocs_dir: Path) -> str:
    def star(m: re.Match) -> str:
        got = _read_include(m.group("path"), mkdocs_dir)
        if got is None:
            return ""
        code, lang = got
        ln = LN_OPT.search(m.group("opts"))
        if ln:
            code = _select_lines(code, ln.group("ranges"))
        return f"```{lang}\n{code}\n```"

    def bang(m: re.Match) -> str:
        got = _read_include(m.group("path"), mkdocs_dir)
        # Bang includes usually sit inside an existing fenced block: insert raw content.
        return got[0] if got else ""

    text = STAR_INCLUDE.sub(star, text)
    return BANG_INCLUDE.sub(bang, text)


def clean(text: str) -> str:
    text = FRONT_MATTER.sub("", text, count=1)
    text = HTML_STYLE.sub("", text)
    return text


def load_document(md_file: Path, *, repo_dir: Path, docs_root: str, mkdocs_dir: Path, base_url: str) -> Document:
    raw = md_file.read_text(encoding="utf-8")
    text = inline_includes(clean(raw), mkdocs_dir)
    m = TITLE.search(text)
    title = split_anchor(m.group(1))[0] if m else md_file.stem.replace("-", " ").title()
    rel_docs = md_file.relative_to(repo_dir / docs_root).as_posix()
    return Document(
        doc_path=md_file.relative_to(repo_dir).as_posix(),
        title=title,
        url=doc_url(rel_docs, base_url),
        text=text,
    )


def load_collection(
    repo_dir: Path, *, docs_glob: str, docs_root: str, base_url: str, exclude: list[str] | None = None
) -> list[Document]:
    docs_root_dir = repo_dir / docs_root
    mkdocs_dir = docs_root_dir.parent  # docs/en, where mkdocs.yml lives
    files = sorted(
        f for f in repo_dir.glob(docs_glob)
        if not any(PurePosixPath(f.relative_to(repo_dir).as_posix()).match(pat) for pat in exclude or [])
    )
    return [
        load_document(f, repo_dir=repo_dir, docs_root=docs_root, mkdocs_dir=mkdocs_dir, base_url=base_url)
        for f in files
    ]
