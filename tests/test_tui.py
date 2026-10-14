import io
import time

import pytest
from rich.console import Console

from simple_file_tts import tui
from simple_file_tts.audio import NullAudio
from simple_file_tts.engine import FakeEngine
from simple_file_tts.keys import parse
from simple_file_tts.player import Player
from simple_file_tts.text import segment

# Blocks: [0: A1 A2 A3] [1: B1] [2: C1 C2]
SEGMENTS = segment("A one. A two. A three.\n\nB one.\n\nC one. C two.")


@pytest.mark.parametrize(
    "data, keys",
    [
        ("q", ["q"]),
        (" ", ["space"]),
        ("\x1b[D\x1b[C\x1b[A\x1b[B", ["left", "right", "up", "down"]),
        ("\x1bOD", ["left"]),  # arrows in application-cursor mode
        ("\x1b", ["esc"]),
        ("\x1b[15~5", ["5"]),  # an F-key is skipped
        ("+-", ["+", "-"]),
    ],
)
def test_parse_keys(data, keys):
    assert parse(data) == keys


@pytest.mark.parametrize(
    "index, direction, expected",
    [
        (1, +1, 3),  # down from the middle of A: start of B
        (5, +1, 5),  # down in the last block: stay
        (2, -1, 0),  # up from the middle of A: start of A
        (3, -1, 0),  # up from the start of B: start of A
        (5, -1, 4),  # up from the middle of C: start of C
        (4, -1, 3),  # up from the start of C: start of B
        (0, -1, 0),  # up at the very start: stay
    ],
)
def test_paragraph_navigation(index, direction, expected):
    assert tui.paragraph_start(SEGMENTS, index, direction) == expected


def test_percent_jumps():
    assert [tui.percent_index(200, d) for d in (0, 1, 5, 9)] == [0, 20, 100, 180]
    assert tui.percent_index(3, 9) == 2


def render(screen, width=60):
    console = Console(file=io.StringIO(), width=width, record=True)
    console.print(screen.render())
    return console.export_text()


def test_screen_shows_neighbours_progress_and_time():
    screen = tui.Screen("notes.md", SEGMENTS, "af_heart", 1.2, index=1, left=125, status="playing")
    text = render(screen)
    assert "notes.md · af_heart · 1.2x" in text
    assert "A one." in text and "▶ A two." in text and "A three." in text
    assert "2/6 · ~2 min left" in text


def test_screen_when_paused_and_at_the_edges():
    first = render(tui.Screen("x", SEGMENTS, "af_heart", 1.0, index=0, status="paused"))
    assert "‖ A one." in first and "1/6 · paused" in first
    last = render(tui.Screen("x", SEGMENTS, "af_heart", 1.0, index=5, left=3, status="playing"))
    assert "C one." in last and "▶ C two." in last and "~3 s left" in last


class ScriptedKeys:
    """Hands out one batch of keys per read(), waiting `timeout` each time like a real keyboard."""

    def __init__(self, *batches):
        self.batches = list(batches)

    def read(self, timeout):
        time.sleep(timeout)
        return self.batches.pop(0) if self.batches else []


def run(*batches, pace=1):  # real time: "A one." takes ~0.4 s, far longer than a key press
    engine = FakeEngine()
    player = Player(engine, SEGMENTS, "af_heart", 1.0, NullAudio(engine.sample_rate, pace=pace))
    screen = tui.Screen("t", SEGMENTS, "af_heart", 1.0)
    console = Console(file=io.StringIO(), force_terminal=True, width=80)
    started = time.monotonic()
    try:
        tui.run(player, screen, ScriptedKeys(*batches), console)
    finally:
        player.close()
    return player, screen, time.monotonic() - started


def test_runs_to_the_end_without_keys():
    player, screen, _ = run(pace=200)
    assert player.state == "closed" and screen.index == 5


def test_q_quits_early():
    _, screen, elapsed = run([], ["q"])
    assert elapsed < 0.5 and screen.index == 0


def test_keys_move_pause_and_change_speed():
    player, screen, _ = run([], ["down"], [], ["space"], [], ["+", "+"], [], ["q"])
    assert screen.index == 3  # start of block B
    assert screen.status == "paused"
    assert screen.speed == 1.2 and player._speed == 1.2


def test_speed_stays_in_range():
    _, screen, _ = run(["-"] * 8, ["q"])
    assert screen.speed == 0.5


def test_digit_jumps_near_the_end():
    _, screen, _ = run([], ["9"], ["q"])
    assert screen.index == 5


def test_a_jump_is_not_undone_by_events_queued_before_it():
    _, screen, _ = run(["9"], [], [], [], ["q"])  # plenty of loop turns for stale events to arrive
    assert screen.index == 5
