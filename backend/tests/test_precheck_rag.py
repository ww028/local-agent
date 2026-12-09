from app.precheck_rag import SOURCE, rank, split


def test_rule_paragraphs_point_back_to_source():
    text = SOURCE.read_text(encoding='utf-8')
    lines = text.splitlines()
    rows = split(text)
    assert len(rows) == 11
    assert len({row['id'] for row in rows}) == 11
    for row in rows:
        assert '\n'.join(lines[row['start_line'] - 1:row['end_line']]) == row['text']


def test_scope_filter_runs_before_ranking_and_notes_are_not_evidence():
    rows = split(SOURCE.read_text(encoding='utf-8'))
    by_field = {'申请人姓名': (1.0, 0.0), '联系人邮箱': (0.0, 1.0), 'info': (-1.0, 0.0)}
    vectors = [by_field[row['field']] for row in rows]
    evidence, hits, incomplete = rank(rows, vectors, [(1, 0), (0, 1)], 'campus', 'staff')
    assert {row['id'] for row in evidence} == {'R101', 'R103'}
    assert not incomplete
    assert all(not any(key.startswith(('R2', 'R3', 'P2', 'P3')) or key == 'R102' for key in hit['ids']) for hit in hits)


def test_missing_conflicting_evidence_is_not_complete():
    rows = split(SOURCE.read_text(encoding='utf-8'))
    by_field = {'申请人姓名': (1.0, 0.0), '联系人邮箱': (0.0, 1.0), 'info': (-1.0, 0.0)}
    vectors = [by_field[row['field']] for row in rows]
    evidence, _, incomplete = rank(rows, vectors, [(1, 0), (0, 1)], 'community', 'student', top_k=1)
    assert {row['id'] for row in evidence} == {'R201', 'R202'}
    assert incomplete == {'联系人邮箱'}
