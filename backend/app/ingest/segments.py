"""Line-preserving structure segmentation and per-segment chunking.

Segments are the unit for summaries and citations. They are derived only from
the document text: explicit patterns, Markdown headings, volume headings, or a
bounded fallback window. No database or model state is read here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.ingest.chunker import Chunk, chunk_markdown

MAX_SEGMENTS = 5000
MAX_PATTERN = 100
MAX_TITLE = 200
MAX_BOUNDARY_LINE = 120

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_VOLUME = re.compile(
    r"^\s*(?:第\s*[〇零一二三四五六七八九十百千0-9]+\s*卷"
    r"|卷\s*[之第]?\s*[〇零一二三四五六七八九十百千0-9]+)"
)


@dataclass
class Segment:
    segment_id: str
    ordinal: int
    title: str | None
    text: str
    start_line: int
    end_line: int
    char_count: int
    chunk_start_order: int = 0
    chunk_end_order: int = -1


def _truncate_title(value: str) -> str:
    return " ".join(value.split())[:MAX_TITLE]


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    result: list[tuple[int, int, str]] = []
    fence: str | None = None
    for index, line in enumerate(lines):
        marker = _FENCE.match(line)
        if marker:
            char = marker[1][0]
            if fence is None:
                fence = char
            elif fence == char:
                fence = None
            continue
        if fence is not None:
            continue
        match = _HEADING.match(line.rstrip())
        if match:
            result.append((index, len(match[1]), _truncate_title(match[2])))
    return result


def _heading_level(headings: list[tuple[int, int, str]]) -> int | None:
    counts: dict[int, int] = {}
    for _, level, _ in headings:
        counts[level] = counts.get(level, 0) + 1
    if not counts:
        return None
    for level in sorted(counts):
        if counts[level] >= 2:
            return level
    return min(counts)


def _split_at(
    lines: list[str], positions: list[int], titles: list[str | None]
) -> list[tuple[int, int, str | None]]:
    specs: list[tuple[int, int, str | None]] = []
    if positions[0] > 0 and any(line.strip() for line in lines[: positions[0]]):
        specs.append((0, positions[0], None))
    for index, start in enumerate(positions):
        end = positions[index + 1] if index + 1 < len(positions) else len(lines)
        if end > start:
            specs.append((start, end, titles[index]))
    return specs


def _pattern_positions(lines: list[str], pattern: str) -> list[int]:
    if len(pattern) > MAX_PATTERN:
        raise ValueError("Segment pattern is too long")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise ValueError("Invalid segment pattern") from exc
    positions = []
    for index, line in enumerate(lines):
        candidate = line.strip()
        if candidate and len(candidate) <= MAX_BOUNDARY_LINE and compiled.search(candidate):
            positions.append(index)
    return positions


def _fallback_specs(
    lines: list[str], target_chars: int
) -> list[tuple[int, int, str | None]]:
    prefix = [0]
    for line in lines:
        prefix.append(prefix[-1] + len(line))
    specs: list[tuple[int, int, str | None]] = []
    start = 0
    while start < len(lines):
        target = prefix[start] + target_chars
        end = start + 1
        while end < len(lines) and prefix[end + 1] <= target:
            end += 1
        split = end
        for candidate in range(end, start, -1):
            if candidate < len(lines) and not lines[candidate - 1].strip():
                split = candidate
                break
        if split <= start:
            split = end
        specs.append((start, split, None))
        start = split
    # Fold tiny tail sections into the previous section.
    merged: list[tuple[int, int, str | None]] = []
    for start, end, title in specs:
        body = "".join(lines[start:end])
        if merged and len(body.strip()) < 200 and title is None:
            previous = merged.pop()
            merged.append((previous[0], end, previous[2]))
        else:
            merged.append((start, end, title))
    return merged


def segment_document(
    text: str,
    *,
    document_id: str,
    pattern: str | None = None,
    fallback_chars: int = 8000,
) -> list[Segment]:
    """Split text into ordered line ranges. Explicit pattern wins over auto."""
    if not text.strip():
        return []
    lines = text.splitlines(keepends=True)
    specs: list[tuple[int, int, str | None]] = []

    if pattern:
        positions = _pattern_positions(lines, pattern)
        if positions:
            specs = _split_at(lines, positions, [_truncate_title(lines[i]) for i in positions])

    if not specs:
        headings = _headings(lines)
        level = _heading_level(headings)
        if level is not None:
            chosen = [(index, title) for index, depth, title in headings if depth == level]
            specs = _split_at(
                lines,
                [index for index, _ in chosen],
                [title for _, title in chosen],
            )

    if not specs:
        positions = [
            index
            for index, line in enumerate(lines)
            if len(line.strip()) <= MAX_BOUNDARY_LINE and _VOLUME.match(line)
        ]
        if len(positions) >= 2:
            specs = _split_at(
                lines,
                positions,
                [_truncate_title(lines[i]) for i in positions],
            )

    if not specs:
        specs = _fallback_specs(lines, fallback_chars)

    segments: list[Segment] = []
    for start, end, title in specs:
        body = "".join(lines[start:end])
        if not body.strip():
            continue
        ordinal = len(segments)
        segments.append(
            Segment(
                segment_id=f"{document_id}:s{ordinal}",
                ordinal=ordinal,
                title=title,
                text=body,
                start_line=start + 1,
                end_line=end,
                char_count=len(body),
            )
        )
    if len(segments) > MAX_SEGMENTS:
        raise ValueError("Document has too many sections")
    return segments


def _combine_heading(segment: Segment, piece_heading: str | None) -> str | None:
    if not piece_heading:
        return segment.title
    if not segment.title:
        return piece_heading
    if piece_heading == segment.title or piece_heading.startswith(segment.title + " / "):
        return piece_heading
    return f"{segment.title} / {piece_heading}"


def chunk_segments(
    segments: list[Segment],
    *,
    chunk_size: int,
    overlap: int,
    document_id: str,
) -> list[Chunk]:
    """Chunk each segment independently so no chunk crosses a segment boundary."""
    pieces: list[Chunk] = []
    for segment in segments:
        first_order = len(pieces)
        for piece in chunk_markdown(
            segment.text,
            chunk_size=chunk_size,
            overlap=overlap,
            document_id=document_id,
        ):
            order = len(pieces)
            offset = segment.start_line - 1
            pieces.append(
                Chunk(
                    chunk_id=f"{document_id}:{order}",
                    heading=_combine_heading(segment, piece.heading),
                    text=piece.text,
                    order=order,
                    start_line=offset + piece.start_line,
                    end_line=offset + piece.end_line,
                    segment_id=segment.segment_id,
                )
            )
        segment.chunk_start_order = first_order
        segment.chunk_end_order = len(pieces) - 1 if len(pieces) > first_order else -1
    return pieces
