import json
import queue
import subprocess
import sys
import threading

import pytest

from simple_file_tts.rpc import Lines, shifted

CORE = [sys.executable, "-m", "simple_file_tts", "--engine", "fake", "--audio", "null", "--rpc"]
LONG = "This sentence is long" + " and it goes on" * 16 + "."  # plays for ~0.4 s at the fake 50x pace


class Core:
    """The core in --rpc mode, as an editor sees it."""

    def __init__(self):
        self.process = subprocess.Popen(CORE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.events = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.events.put(json.loads(line))

    def send(self, **command):
        self.process.stdin.write(json.dumps(command) + "\n")
        self.process.stdin.flush()

    def expect(self, kind, timeout=5):
        """The next event of this kind; fails if it doesn't come."""
        while True:
            event = self.events.get(timeout=timeout)
            if event["event"] == kind:
                return event

    def close(self):
        self.process.stdin.close()
        return self.process.wait(timeout=5)


@pytest.fixture
def core():
    core = Core()
    yield core
    if core.process.poll() is None:
        core.close()


def test_positions_are_rows_and_byte_columns():
    lines = Lines("# Café\n\nÜber alles.")
    assert lines.position(6) == [0, 7]  # after "Café": é is two bytes
    assert lines.position(8) == [2, 0]
    assert lines.offset(2, 3) == 10  # byte 3 of "Über" is after "Üb"
    assert lines.offset(9, 99) == len(lines.text)  # past the end: clamped
    assert shifted([0, 4], [10, 6]) == [10, 10] and shifted([1, 4], [10, 6]) == [11, 4]


def test_ready_load_play_finish_and_exit(core):
    assert core.expect("ready")["protocol"] == 1
    text = "# Café\n\nÜber alles. Second one.\n"
    core.send(cmd="load", text=text, cursor=[2, 13], voice="af_heart", speed=1.0)  # not your config file
    loaded = core.expect("loaded")
    assert loaded == {"event": "loaded", "ranges": [[0, 0, 0, 7], [2, 0, 2, 12], [2, 13, 2, 24]], "start": 2}
    playing = core.expect("playing")
    assert (playing["index"], playing["total"], playing["voice"], playing["speed"]) == (2, 3, "af_heart", 1.0)
    core.expect("finished")
    assert core.close() == 0


def test_a_selection_points_into_the_buffer(core):
    core.send(cmd="load", text="alles. Next\none.", offset=[2, 7])
    assert core.expect("loaded")["ranges"] == [[2, 7, 2, 13], [2, 14, 3, 4]]


def test_controls(core):
    core.send(cmd="load", text=f"One. {LONG} {LONG}", voice="af_heart", speed=1.0)
    assert core.expect("playing")["index"] == 0
    core.send(cmd="seek", to=1)
    assert core.expect("playing")["index"] == 1
    core.send(cmd="pause")
    core.expect("paused")
    core.send(cmd="pause")
    core.expect("resumed")
    core.send(cmd="set", voice="bm_george", speed=1.5)
    playing = core.expect("playing")
    assert (playing["index"], playing["voice"], playing["speed"]) == (1, "bm_george", 1.5)
    core.send(cmd="skip", by=1)
    assert core.expect("playing")["index"] == 2
    core.send(cmd="stop")
    core.expect("stopped")


def test_a_new_load_replaces_the_old_one_in_order(core):
    core.send(cmd="load", text=LONG)
    core.expect("playing")
    core.send(cmd="load", text="Another text.")
    events = [core.expect(kind)["event"] for kind in ("stopped", "loaded", "playing")]
    assert events == ["stopped", "loaded", "playing"]


@pytest.mark.parametrize(
    "command, error",
    [
        ({"cmd": "load", "text": "```\ncode\n```"}, "nothing to read"),
        (
            {"cmd": "load", "text": "Hi.\n\n```\ncode\n```", "cursor": [3, 0]},
            "nothing to read after the cursor",
        ),
        ({"cmd": "load", "text": "Hi.", "voice": "nobody"}, "unknown voice 'nobody'"),
        ({"cmd": "set", "speed": 9}, "speed must be a number from 0.5 to 2.0"),
        ({"cmd": "dance"}, "unknown command 'dance'"),
        ({"cmd": "skip"}, "bad command"),
    ],
)
def test_errors_are_reported_and_the_core_keeps_going(core, command, error):
    core.send(**command)
    assert error in core.expect("error")["text"]
    core.send(cmd="voices")
    assert core.expect("voices")["voices"] == ["af_heart", "bm_george"]


def test_closing_stdin_stops_playback_and_exits(core):
    core.send(cmd="load", text=LONG)
    core.expect("playing")
    assert core.close() == 0
    core.expect("stopped")
