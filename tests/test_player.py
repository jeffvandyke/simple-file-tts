import queue
import time

import pytest

from simple_file_tts.audio import NullAudio
from simple_file_tts.engine import FakeEngine
from simple_file_tts.player import Player
from simple_file_tts.text import segment

# Six sentences of ~60 characters: ~4 s each at real time, ~0.1 s at pace 40.
TEXT = "\n\n".join(f"Sentence number {n} is long enough to take a little while to say." for n in range(6))


def make_player(text=TEXT, pace=40, **engine_options):
    engine = FakeEngine(**engine_options)
    return Player(engine, segment(text), "af_heart", 1.0, NullAudio(engine.sample_rate, pace=pace))


def events_until(player, kind, timeout=10):
    events, deadline = [], time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            event = player.events.get(timeout=0.05)
        except queue.Empty:
            continue
        events.append(event)
        if event[0] == kind:
            return events
    raise AssertionError(f"no {kind!r} event within {timeout} s; got {events}")


def played(events):
    return [data["index"] for kind, data in events if kind == "playing"]


@pytest.fixture
def player():
    p = make_player()
    yield p
    p.close()


def test_plays_everything_in_order(player):
    player.play()
    events = events_until(player, "finished")
    assert played(events) == [0, 1, 2, 3, 4, 5]
    assert player.state == "finished"


def test_starts_where_asked(player):
    player.play(3)
    assert played(events_until(player, "finished")) == [3, 4, 5]


def test_time_left_counts_down(player):
    player.play()
    lefts = [d["left"] for k, d in events_until(player, "finished") if k == "playing"]
    assert lefts == sorted(lefts, reverse=True)
    assert lefts[0] > 20 and lefts[-1] >= 0


def test_seek_while_playing(player):
    player.play()
    events_until(player, "playing")
    player.seek(4)
    events = events_until(player, "finished")
    assert played(events)[-2:] == [4, 5]
    assert 2 not in played(events)


def test_skip_back_replays_previous(player):
    player.play(2)
    events_until(player, "playing")
    player.skip(-1)
    assert played(events_until(player, "finished")) == [1, 2, 3, 4, 5]


def test_pause_holds_position_until_resumed(player):
    player.play()
    events_until(player, "playing")
    player.toggle_pause()
    events_until(player, "paused")
    position = (player._index, player._pos)
    time.sleep(0.3)
    assert (player._index, player._pos) == position
    player.toggle_pause()
    events = events_until(player, "finished")
    assert events[0][0] == "resumed"


def test_configure_restarts_the_current_sentence(player):
    player.play()
    events_until(player, "playing")
    player.configure(speed=1.5)
    events = events_until(player, "finished")
    assert played(events)[0] == 0  # sentence 0 again, at the new speed
    assert played(events)[-1] == 5


def test_seek_after_finishing_plays_again(player):
    player.play(5)
    events_until(player, "finished")
    player.seek(4)
    assert played(events_until(player, "finished")) == [4, 5]


def test_render_errors_skip_the_sentence():
    player = make_player(fail_on="number 2")
    player.play()
    events = events_until(player, "finished")
    player.close()
    errors = [d["text"] for k, d in events if k == "error"]
    assert len(errors) == 1 and "number 2" in errors[0]
    assert played(events) == [0, 1, 2, 3, 4, 5]


def test_slow_rendering_buffers_but_finishes():
    player = make_player(pace=1000, delay=0.05)  # plays far faster than it renders
    player.play()
    events = events_until(player, "finished")
    player.close()
    assert "buffering" in [k for k, _ in events]
    assert played(events) == [0, 1, 2, 3, 4, 5]


def test_block_ends_get_a_pause():
    player = make_player("Same block. Same block.\n\nNew block.")
    player.play()
    events_until(player, "finished")
    player.close()
    durations = {i: len(a) for i, a in player._cache.items()}
    # segment 1 ("Same block.", ends the block) is longer than segment 0 (identical text, mid-block)
    assert durations[1] > durations[0]


def test_close_twice_is_fine(player):
    player.play()
    player.close()
    player.close()
    kinds = []
    while not player.events.empty():
        kinds.append(player.events.get()[0])
    assert kinds.count("stopped") == 1


def test_close_waits_for_the_render_in_progress():
    player = make_player(delay=0.3)
    player.play()
    time.sleep(0.1)  # mid-render
    player.close()
    assert not player._renderer.is_alive()


def test_needs_something_to_play():
    with pytest.raises(ValueError):
        Player(FakeEngine(), [], "af_heart", 1.0, NullAudio(24000))
