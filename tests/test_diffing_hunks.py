from app.services.diffing import apply_hunk_action, list_change_hunks, merge_hunks


def test_list_and_reject_hunk():
    before = "line1\nline2\nline3\n"
    after = "line1\nLINE2\nline3\n"
    hunks = list_change_hunks(before, after)
    assert len(hunks) == 1
    assert hunks[0]["before"] == "line2\n"
    assert hunks[0]["after"] == "LINE2\n"
    rejected, rej_before = apply_hunk_action(before, after, 0, "reject")
    assert rejected == before
    assert rej_before == before
    kept, kept_before = apply_hunk_action(before, after, 0, "keep")
    assert kept == after
    assert kept_before == after  # sole hunk folded into baseline
    assert list_change_hunks(kept_before, kept) == []


def test_keep_advances_baseline_with_remaining():
    before = "a\nb\nc\n"
    after = "A\nb\nC\n"
    hunks = list_change_hunks(before, after)
    assert len(hunks) == 2
    content, new_before = apply_hunk_action(before, after, 0, "keep")
    assert content == after
    remaining = list_change_hunks(new_before, content)
    assert len(remaining) == 1
    assert remaining[0]["after"] == "C\n"


def test_merge_reject_subset():
    before = "a\nb\nc\n"
    after = "A\nb\nC\n"
    hunks = list_change_hunks(before, after)
    assert len(hunks) == 2
    out = merge_hunks(before, after, reject_indices={0})
    assert out == "a\nb\nC\n"
