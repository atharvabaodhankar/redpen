from redpen.diff import FileDiff
from redpen.render import inline_comments, keep, summary_body
from redpen.schema import FileNote, Finding, Review, Risk


def finding(**kw):
    base = dict(
        path="app.py",
        line=2,
        severity="must_fix",
        title="Crash on empty list",
        problem="p",
        fix="f",
        if_skipped="s",
        confidence=0.9,
    )
    return Finding(**(base | kw))


FILES = [FileDiff(path="app.py", commentable={1, 2, 3, 4})]


def test_low_confidence_dropped_and_sorted():
    r = Review(
        summary="s",
        walkthrough=[],
        risks=[],
        findings=[
            finding(severity="nice_to_have", title="a"),
            finding(confidence=0.3, title="b"),
            finding(severity="must_fix", title="c"),
        ],
    )
    assert [f.title for f in keep(r)] == ["c", "a"]


def test_multiline_suggestion_comment():
    comments, outside = inline_comments(
        [finding(line=2, end_line=3, suggestion="x = 1\ny = 2\n")], FILES
    )
    assert outside == []
    c = comments[0]
    assert (c["start_line"], c["line"], c["side"]) == (2, 3, "RIGHT")
    assert "```suggestion\nx = 1\ny = 2\n```" in c["body"]


def test_lines_outside_diff_go_to_summary():
    comments, outside = inline_comments(
        [finding(line=40), finding(path="other.py"), finding(line=4, end_line=5)], FILES
    )
    assert comments == [] and len(outside) == 3


def test_summary_mentions_author_and_card():
    r = Review(
        summary="Adds retries.",
        walkthrough=[FileNote(path="app.py", change="c")],
        risks=[Risk(area="Billing", why="w", level="medium")],
        findings=[],
    )
    body = summary_body(r, [], [], "alice", "https://redpen.example", prefix="@redpen-ab")
    assert "`@redpen-ab pause`" in body
    assert "@alice, adds retries." in body
    assert "https://redpen.example/card.svg?author=alice" in body
    assert "Nothing to fix" in body and "Walkthrough of 1 file<" in body


def test_suggestion_containing_a_fence_stays_intact():
    comments, _ = inline_comments([finding(suggestion="```py\nx = 1\n```")], FILES)
    assert "````suggestion\n```py\nx = 1\n```\n````" in comments[0]["body"]
