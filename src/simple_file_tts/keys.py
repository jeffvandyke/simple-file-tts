"""Single keypresses from the terminal, even when stdin is a pipe (like `less` does it).

Unix reads /dev/tty in cbreak mode (Ctrl-C still interrupts); Windows reads the console directly.
Keys come back as names: "space", "left", "right", "up", "down", "esc", "enter", or the character.
"""

import os
import time

_ARROWS = {"A": "up", "B": "down", "C": "right", "D": "left"}
_SINGLE = {" ": "space", "\x1b": "esc", "\r": "enter", "\n": "enter", "\x03": "ctrl-c"}


def parse(data: str) -> list[str]:
    """Key names in a chunk of terminal input: '\\x1b[D q' -> ['left', 'space', 'q']."""
    keys, i = [], 0
    while i < len(data):
        if data.startswith(("\x1b[", "\x1bO"), i) and data[i + 2 : i + 3] in _ARROWS:
            keys.append(_ARROWS[data[i + 2]])
            i += 3
        elif data.startswith("\x1b[", i):  # another escape sequence (F-keys, etc.): skip it
            i += 2
            while i < len(data) and not data[i].isalpha() and data[i] != "~":
                i += 1
            i += 1
        else:
            keys.append(_SINGLE.get(data[i], data[i]))
            i += 1
    return keys


class KeyReader:
    """The keyboard, opened on creation (raises OSError if there's no terminal); close() or use `with`."""

    def __init__(self):
        if os.name == "nt":
            import msvcrt

            self._msvcrt = msvcrt
            return
        import termios
        import tty

        self._fd = os.open("/dev/tty", os.O_RDONLY)
        try:
            self._saved = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)
        except termios.error as e:
            os.close(self._fd)
            raise OSError(f"not a terminal: {e}") from None

    def close(self):
        if os.name != "nt" and self._fd is not None:
            import termios

            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
            os.close(self._fd)
            self._fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def read(self, timeout: float) -> list[str]:
        """Keys pressed within `timeout` seconds (an empty list if none)."""
        if os.name == "nt":
            return self._read_windows(timeout)
        import select

        ready, _, _ = select.select([self._fd], [], [], timeout)
        return parse(os.read(self._fd, 64).decode(errors="ignore")) if ready else []

    def _read_windows(self, timeout):
        deadline = time.monotonic() + timeout
        keys = []
        while not keys and time.monotonic() < deadline:
            while self._msvcrt.kbhit():
                ch = self._msvcrt.getwch()
                if ch in ("\x00", "\xe0"):  # arrows arrive as a prefix plus a letter
                    keys.append(
                        {"H": "up", "P": "down", "K": "left", "M": "right"}.get(self._msvcrt.getwch(), "")
                    )
                else:
                    keys.append(_SINGLE.get(ch, ch))
            if not keys:
                time.sleep(0.01)
        return [k for k in keys if k]
