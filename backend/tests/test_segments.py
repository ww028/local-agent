"""Tests for structure segmentation and per-segment chunking."""

import pytest

from app.ingest.segments import chunk_segments, segment_document


def test_merged_file_headings_become_volume_segments():
    text = "# 001_周紀\n\n周紀一正文\n\n# 002_秦紀\n\n秦紀一正文"
    segments = segment_document(text, document_id="doc")
    assert [segment.title for segment in segments] == ["001_周紀", "002_秦紀"]
    assert [segment.start_line for segment in segments] == [1, 5]
    assert [segment.end_line for segment in segments] == [4, 7]


def test_sub_headings_are_used_when_multiple_exist():
    text = "# 書\n\n前言\n\n## 周紀一\n\n甲\n\n## 秦紀一\n\n乙"
    segments = segment_document(text, document_id="doc")
    assert [segment.title for segment in segments] == [None, "周紀一", "秦紀一"]
    assert segments[0].text.strip() == "# 書\n\n前言"


def test_chinese_volume_headings_are_detected():
    text = "第一卷 周紀\n\n甲\n\n第二卷秦紀\n\n乙"
    segments = segment_document(text, document_id="doc")
    assert [segment.title for segment in segments] == ["第一卷 周紀", "第二卷秦紀"]


def test_explicit_pattern_wins_over_markdown():
    text = "# 書\n\n== 周紀 ==\n\n甲\n\n== 秦紀 ==\n\n乙"
    segments = segment_document(text, document_id="doc", pattern=r"^== .+ ==$")
    assert [segment.title for segment in segments] == [None, "== 周紀 ==", "== 秦紀 =="]


def test_long_line_does_not_trigger_boundary_pattern():
    text = "第一卷 " + "正文" * 100 + "\n\n第二卷 秦紀\n\n乙"
    segments = segment_document(text, document_id="doc")
    assert len(segments) == 1 and segments[0].title is None


def test_fallback_splits_large_plain_text():
    text = "\n".join(f"第{i}行 " + "文" * 40 for i in range(400))
    segments = segment_document(text, document_id="doc", fallback_chars=1000)
    assert len(segments) > 1
    assert all(segment.char_count > 0 for segment in segments)


def test_chunk_segments_keep_line_offsets_and_segment_ids():
    text = "# 卷一\n\n" + "文" * 700 + "\n\n# 卷二\n\n" + "字" * 700
    segments = segment_document(text, document_id="doc")
    chunks = chunk_segments(segments, chunk_size=300, overlap=50, document_id="doc")
    assert len(chunks) > 2
    assert all(chunk.segment_id for chunk in chunks)
    assert chunks[0].start_line == 1
    assert chunks[-1].segment_id == segments[-1].segment_id
    assert [chunk.order for chunk in chunks] == list(range(len(chunks)))


def test_invalid_pattern_is_rejected():
    with pytest.raises(ValueError):
        segment_document("hello", document_id="doc", pattern="(")
