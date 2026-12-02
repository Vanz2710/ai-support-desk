"""Heading-aware chunking.

- Split a document into sections at Markdown headings (#..####), tracking the heading path.
- Within a section, split into blocks: fenced code blocks are atomic, prose splits at blank lines.
- Pack blocks into chunks of ~TARGET tokens (max MAX), carrying ~OVERLAP tokens of the previous
  chunk's tail when a section spans several chunks. A code block is never split; one that is larger
  than MAX on its own becomes its own chunk.
- Token counts are approximated as len(text) / 4 (good enough for sizing).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from ingest.load_markdown import Document, split_anchor

TARGET_TOKENS = 650
MAX_TOKENS = 800
OVERLAP_TOKENS = 100
MIN_TOKENS = 60  # smaller sections are merged into the previous chunk of the same page

HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


@dataclass
class Chunk:
    doc_path: str
    title: str
    url: str
    heading: str | None
    anchor: str | None
    content: str

    @property
    def content_hash(self) -> str:
        key = f"{self.doc_path}\n{self.heading}\n{self.content}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    @property
    def cite_url(self) -> str:
        return f"{self.url}#{self.anchor}" if self.anchor else self.url


@dataclass
class _Section:
    heading: str | None
    anchor: str | None
    lines: list[str]


def split_sections(text: str) -> list[_Section]:
    sections: list[_Section] = [_Section(None, None, [])]
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else HEADING.match(line)
        if m and len(m.group(1)) >= 2:  # h1 is the page title, kept in the intro section
            heading, anchor = split_anchor(m.group(2))
            sections.append(_Section(heading, anchor, [f"{m.group(1)} {heading}"]))
        elif m:
            sections[-1].lines.append(f"# {split_anchor(m.group(2))[0]}")
        else:
            sections[-1].lines.append(line)
    return [s for s in sections if "\n".join(s.lines).strip()]


def split_blocks(lines: list[str]) -> list[str]:
    """Fenced code blocks stay whole; prose is split at blank lines."""
    blocks: list[str] = []
    cur: list[str] = []
    in_fence = False
    for line in lines:
        if FENCE.match(line):
            if not in_fence:
                if "\n".join(cur).strip():
                    blocks.append("\n".join(cur).strip("\n"))
                cur = [line]
                in_fence = True
            else:
                cur.append(line)
                blocks.append("\n".join(cur))
                cur = []
                in_fence = False
            continue
        if not in_fence and not line.strip():
            if "\n".join(cur).strip():
                blocks.append("\n".join(cur).strip("\n"))
            cur = []
            continue
        cur.append(line)
    if "\n".join(cur).strip():
        blocks.append("\n".join(cur).strip("\n"))
    return blocks


def _tail_overlap(blocks: list[str]) -> list[str]:
    """Last prose blocks of the previous chunk, up to OVERLAP_TOKENS (code is not repeated)."""
    out: list[str] = []
    total = 0
    for b in reversed(blocks):
        if FENCE.match(b) or b.startswith("#"):
            break
        t = approx_tokens(b)
        if total + t > OVERLAP_TOKENS:
            break
        out.insert(0, b)
        total += t
    return out


def pack(blocks: list[str]) -> list[list[str]]:
    chunks: list[list[str]] = []
    cur: list[str] = []
    cur_tokens = 0
    for b in blocks:
        t = approx_tokens(b)
        if cur and cur_tokens + t > MAX_TOKENS or (cur and cur_tokens >= TARGET_TOKENS):
            chunks.append(cur)
            cur = _tail_overlap(cur)
            cur_tokens = sum(approx_tokens(x) for x in cur)
        cur.append(b)
        cur_tokens += t
    if cur:
        chunks.append(cur)
    return chunks


def chunk_document(doc: Document) -> list[Chunk]:
    out: list[Chunk] = []
    for section in split_sections(doc.text):
        blocks = split_blocks(section.lines)
        for i, group in enumerate(pack(blocks)):
            body = "\n\n".join(group)
            # Continuation chunks repeat the heading so each chunk stands on its own.
            if i > 0 and section.heading:
                body = f"## {section.heading} (continued)\n\n{body}"
            prev = out[-1] if out else None
            if (i == 0 and prev is not None and approx_tokens(body) < MIN_TOKENS
                    and approx_tokens(prev.content) + approx_tokens(body) <= MAX_TOKENS):
                prev.content = f"{prev.content}\n\n{body}"
                continue
            out.append(Chunk(doc_path=doc.doc_path, title=doc.title, url=doc.url,
                             heading=section.heading, anchor=section.anchor, content=body))
    return out
