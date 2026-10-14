"""What gets spoken: light markdown cleanup, then chunking into segments.

Pure functions, standard library only. Each segment keeps its exact span in the original text
(for highlighting) next to the cleaned-up `speech` that is sent to the voice.
"""

import html
import re
from dataclasses import dataclass

MAX_LEN = 300  # longer segments are split at punctuation, or else at a space


@dataclass(frozen=True)
class Segment:
    start: int  # character offsets into the original text
    end: int
    speech: str  # what the voice says
    block: int  # paragraph / heading / list item / table row number; a change means a short pause


def segment(text: str) -> list[Segment]:
    """Split text into speakable segments, in reading order.

    Today a segment is a sentence (long ones split). This is the only place that decides, so a
    different chunking strategy only changes this module.
    """
    segments = []
    for block, (start, end) in enumerate(_blocks(text)):
        for s, e in _sentences(text, start, end):
            speech = clean(text[s:e])
            if speech:
                segments.append(Segment(s, e, speech, block))
    return segments


# --- Pass 1: blocks ------------------------------------------------------------------------------

_FRONT_MATTER = re.compile(r"---[ \t]*\r?\n.*?\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)", re.DOTALL)
_FENCE = re.compile(r"[ \t]{0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"[ \t]{0,3}#{1,6}(?:[ \t]|$)")
_ITEM = re.compile(r"[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+")
_TABLE_ROW = re.compile(r"[ \t]*\|")
# Thematic breaks and setext underlines (---, ***, ===), and table separator rows (|---|:--:|).
_RULE = re.compile(
    r"[ \t]*(?:([-*_=])[ \t]*(?:\1[ \t]*){2,}"
    r"|\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)+\|?)[ \t]*$"
)


def _blocks(text):
    """(start, end) of each block. Blank lines end a block; headings, list items and table rows
    start a new one; any other line continues the current block (soft-wrapped paragraphs)."""
    blocks, current, fence = [], None, None
    front_matter = _FRONT_MATTER.match(text)
    pos = front_matter.end() if front_matter else 0
    for line in text[pos:].splitlines(keepends=True):
        start, pos = pos, pos + len(line)
        body = line.rstrip("\r\n")
        if fence:
            if body.strip().startswith(fence):
                fence = None
            continue
        if opening := _FENCE.match(body):
            fence, current = opening.group(1), None
            continue
        if not body.strip() or _RULE.match(body):
            current = None
            continue
        end = start + len(body)
        starts_block = _HEADING.match(body) or _ITEM.match(body) or _TABLE_ROW.match(body)
        if current is None or starts_block:
            current = [start, end]
            blocks.append(current)
        else:
            current[1] = end
        if _HEADING.match(body):
            current = None  # a heading is always a single line
    return blocks


# --- Pass 2: sentences ---------------------------------------------------------------------------

_SENTENCE_END = re.compile(r"[.!?…]+[\"'”’)\]*_]*(?=\s)")


def _sentences(text, start, end):
    """(start, end) of each sentence in a block, none longer than MAX_LEN."""
    item = _ITEM.match(text, start, end)  # so "1. Install it" isn't split after "1."
    cuts = [m.end() for m in _SENTENCE_END.finditer(text, item.end() if item else start, end)]
    spans, s = [], start
    for cut in [*cuts, end]:
        spans.extend(_split_long(text, s, cut))
        s = cut
    return [(a, b) for a, b in spans if a < b]


def _split_long(text, s, e):
    s, e = _trim(text, s, e)
    while e - s > MAX_LEN:
        window = text[s : s + MAX_LEN]
        cut = max(window.rfind(c) for c in ",;:—")
        if cut < MAX_LEN // 3:
            cut = max(window.rfind(" "), window.rfind("\n"))
        if cut <= 0:
            cut = MAX_LEN - 1
        yield s, s + cut + 1
        s, e = _trim(text, s + cut + 1, e)
    yield s, e


def _trim(text, s, e):
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return s, e


# --- Pass 3: cleanup -----------------------------------------------------------------------------

_CLEANUP = [
    (re.compile(r"(?m)^[ \t]*(?:>[ \t]?)+"), ""),  # blockquote markers
    (re.compile(r"(?m)^[ \t]{0,3}#{1,6}[ \t]*"), ""),  # heading markers
    (re.compile(r"(?m)^[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+(?:\[[ xX]\][ \t]+)?"), ""),  # list markers
    (re.compile(r"\[\^[^\]]*\]"), ""),  # footnote references
    (re.compile(r"!\[([^\]]*)\]\([^)]*\)"), r"\1"),  # images → alt text
    (re.compile(r"\[([^\]]+)\](?:\([^)]*\)|\[[^\]]*\])"), r"\1"),  # links → link text
    (re.compile(r"<https?://[^>]*>|https?://\S+"), "link"),  # bare URLs
    (re.compile(r"<[^>]+>"), ""),  # HTML tags
    (re.compile(r"\*\*|__|~~|`+|(?<!\w)[*_]|[*_](?!\w)"), ""),  # emphasis, code ticks
    (re.compile(r"(?m)^[ \t]*\||\|[ \t]*$"), ""),  # table row edges
    (re.compile(r"[ \t]*\|[ \t]*"), ", "),  # table cells
    (re.compile(r"\s+"), " "),
]
_CLOSERS = "\"'”’)]»"


def clean(raw: str) -> str:
    """The speakable version of a piece of markdown, or "" if nothing is left to say."""
    s = raw
    for pattern, replacement in _CLEANUP:
        s = pattern.sub(replacement, s)
    s = html.unescape(s).strip()
    if not any(c.isalnum() for c in s):
        return ""
    # A heading or list item without punctuation still gets a sentence's falling tone.
    return s if s.rstrip(_CLOSERS)[-1:] in tuple(".!?…,;:") else s + "."
