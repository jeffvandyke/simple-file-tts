import pytest

from simple_file_tts.text import MAX_LEN, clean, segment


def said(text):
    return [s.speech for s in segment(text)]


def spans(text):
    return [text[s.start : s.end] for s in segment(text)]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("One sentence. Another one! A third? Yes.", ["One sentence.", "Another one!", "A third?", "Yes."]),
        (
            "A paragraph that is\nsoft wrapped across\nlines.",
            ["A paragraph that is soft wrapped across lines."],
        ),
        ("Version 1.2 is out. It costs $3.50 now.", ["Version 1.2 is out.", "It costs $3.50 now."]),
        ('She said "Stop." Then left.', ['She said "Stop."', "Then left."]),
        ("Wait... what?! Okay.", ["Wait...", "what?!", "Okay."]),
        ("**Done.** Next step.", ["Done.", "Next step."]),
        ("No final punctuation", ["No final punctuation."]),
        (
            "Windows line endings.\r\nStill one paragraph.\r\n",
            ["Windows line endings.", "Still one paragraph."],
        ),
        ("", []),
        ("   \n\n  ", []),
    ],
)
def test_sentences(text, expected):
    assert said(text) == expected


def test_abbreviations_split_and_that_is_fine():
    assert said("See e.g. the docs.") == ["See e.g.", "the docs."]


def test_headings_are_their_own_block_and_get_a_period():
    segs = segment("# Install\nRun it now.\n\n## Usage\n")
    assert [s.speech for s in segs] == ["Install.", "Run it now.", "Usage."]
    assert len({s.block for s in segs}) == 3


def test_list_items():
    text = "- first item\n- second item\n  continues here\n1. Numbered step. With two sentences.\n2) other\n"
    assert said(text) == [
        "first item.",
        "second item continues here.",
        "Numbered step.",
        "With two sentences.",
        "other.",
    ]


def test_task_list_boxes_are_dropped():
    assert said("- [ ] todo\n- [x] done\n") == ["todo.", "done."]


def test_code_fences_and_front_matter_are_skipped():
    text = "---\ntitle: Notes\n---\nIntro.\n\n```python\nprint('hi')\n```\n\n~~~\nraw\n~~~\nOutro.\n"
    assert said(text) == ["Intro.", "Outro."]


def test_unclosed_fence_skips_the_rest():
    assert said("Before.\n```\ncode\nmore code\n") == ["Before."]


def test_a_leading_rule_without_closing_is_not_front_matter():
    assert said("---\nHello.\n") == ["Hello."]


def test_rules_and_setext_underlines_are_silent():
    assert said("Title\n=====\n\nText.\n\n---\n\n* * *\nMore.") == ["Title.", "Text.", "More."]


def test_inline_markdown_cleanup():
    text = (
        "Read [the guide](https://x.io/guide) and ![a diagram](d.png). "
        "Visit https://example.com/page for more. "
        "Call `run()` with **bold**, *italic*, _under_ and ~~old~~ text. "
        "Keep snake_case<br> names. Footnote[^1] here. Tom &amp; Jerry."
    )
    assert said(text) == [
        "Read the guide and a diagram.",
        "Visit link for more.",
        "Call run() with bold, italic, under and old text.",
        "Keep snake_case names.",
        "Footnote here.",
        "Tom & Jerry.",
    ]


def test_blockquotes_join_across_lines():
    assert said("> Quoted text that\n> wraps. Second.\n") == ["Quoted text that wraps.", "Second."]


def test_tables_read_row_by_row():
    text = "| Name | Size |\n|------|:----:|\n| int8 | 92 MB |\n| fp32 | 326 MB |\n"
    assert said(text) == ["Name, Size.", "int8, 92 MB.", "fp32, 326 MB."]


def test_nothing_speakable_is_dropped():
    assert said("---\n\n***\n\n| --- |\n\n![](x.png)\n") == []


def test_long_sentences_are_split_at_punctuation():
    clause = "this clause keeps going for a while"
    text = ", ".join([clause] * 20) + "."
    parts = said(text)
    assert len(parts) > 1
    assert all(len(p) <= MAX_LEN + 1 for p in parts)  # +1 for an added period
    assert all(p.endswith(",") for p in parts[:-1])  # no falling tone mid-sentence
    assert " ".join(parts) == text


def test_long_runs_without_punctuation_split_at_spaces():
    text = " ".join(["word"] * 200)
    assert all(len(p) <= MAX_LEN + 1 for p in said(text))


def test_spans_point_at_the_original_text():
    text = "# Title\n\nSome *emphasis* here. And [a link](http://x).\n"
    assert spans(text) == ["# Title", "Some *emphasis* here.", "And [a link](http://x)."]


def test_blocks_number_paragraphs():
    segs = segment("A. B.\n\nC.")
    assert segs[0].block == segs[1].block != segs[2].block


def test_clean_alone():
    assert clean("## Hello *there*") == "Hello there."
    assert clean("![](x.png)") == ""
