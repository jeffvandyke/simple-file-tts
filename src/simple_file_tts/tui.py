"""The terminal screen: what's being read, a progress bar, and single-key controls."""

import queue
from dataclasses import dataclass

from rich.console import Console, Group
from rich.live import Live
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from .config import SPEEDS

HINTS = "space pause · ←/→ skip · ↑/↓ paragraph · 0–9 jump · +/- speed · q quit"
SPEED_STEP = 0.1
MARKERS = {"playing": "▶", "paused": "‖", "loading": "…"}


@dataclass
class Screen:
    title: str
    segments: list
    voice: str
    speed: float
    index: int = 0
    left: int | None = None  # estimated seconds to go
    status: str = "loading"  # playing | paused | loading

    def render(self) -> Group:
        n, i = len(self.segments), self.index
        text = Table.grid(padding=(0, 1))
        text.add_column(width=1, no_wrap=True)
        text.add_column(ratio=1)
        if i > 0:
            text.add_row("", _dim(self.segments[i - 1].speech))
        text.add_row(Text(MARKERS[self.status], style="bold"), Text(self.segments[i].speech, style="bold"))
        if i + 1 < n:
            text.add_row("", _dim(self.segments[i + 1].speech))
        bar = Table.grid(padding=(0, 1))
        bar.add_column(ratio=1)
        bar.add_column(no_wrap=True)
        bar.add_row(ProgressBar(total=n, completed=i + 1), f"{i + 1}/{n}{self._status_text()}")
        header = Text(f"{self.title} · {self.voice} · {self.speed:.1f}x", style="dim")
        return Group(header, Text(), text, Text(), bar, Text(HINTS, style="dim"))

    def _status_text(self):
        if self.status == "paused":
            return " · paused"
        if self.left is None:
            return ""
        return f" · ~{self.left // 60} min left" if self.left >= 60 else f" · ~{max(1, self.left)} s left"


def _dim(speech):
    return Text(speech, style="dim", no_wrap=True, overflow="ellipsis")


def run(player, screen: Screen, keys, console: Console | None = None):
    """Show the screen and act on keys until the text is finished or the user quits."""
    with Live(get_renderable=screen.render, console=console, transient=True, refresh_per_second=8) as live:
        player.play(screen.index)
        while True:
            for kind, data in _drain(player.events):
                if kind == "playing" and data["index"] == player.index:  # skip any queued before a jump
                    screen.index, screen.left, screen.status = data["index"], data["left"], "playing"
                elif kind in ("buffering", "paused", "resumed"):
                    screen.status = {"buffering": "loading", "paused": "paused", "resumed": "playing"}[kind]
                elif kind == "error":
                    live.console.print(Text(data["text"], style="red"))
                elif kind == "finished":
                    return
            for key in keys.read(0.05):
                if not _handle(key, player, screen):
                    return
            live.refresh()


def _handle(key, player, screen) -> bool:
    """Act on one key. False means quit."""
    segments, index = screen.segments, screen.index
    if key in ("q", "esc", "ctrl-c"):
        return False
    if key == "space":
        player.toggle_pause()
    elif key in ("left", "h"):
        _jump(player, screen, index - 1)
    elif key in ("right", "l"):
        _jump(player, screen, index + 1)
    elif key in ("up", "k"):
        _jump(player, screen, paragraph_start(segments, index, -1))
    elif key in ("down", "j"):
        _jump(player, screen, paragraph_start(segments, index, +1))
    elif key.isdigit():
        _jump(player, screen, percent_index(len(segments), int(key)))
    elif key in ("+", "="):
        _change_speed(player, screen, +SPEED_STEP)
    elif key in ("-", "_"):
        _change_speed(player, screen, -SPEED_STEP)
    return True


def _jump(player, screen, index):
    screen.index = max(0, min(index, len(screen.segments) - 1))  # shown now, confirmed by "playing"
    player.seek(screen.index)


def _change_speed(player, screen, delta):
    speed = round(min(SPEEDS[1], max(SPEEDS[0], screen.speed + delta)), 1)
    if speed != screen.speed:
        screen.speed = speed
        player.configure(speed=speed)


def paragraph_start(segments, index: int, direction: int) -> int:
    """Where ↑/↓ go. Down: the next block's first segment (or stay, if this is the last block).
    Up: the start of this block, or of the previous block when already at the start."""
    block = segments[index].block
    if direction > 0:
        return next((i for i in range(index + 1, len(segments)) if segments[i].block != block), index)
    start = _block_start(segments, index)
    return start if start < index or start == 0 else _block_start(segments, start - 1)


def _block_start(segments, index):
    while index > 0 and segments[index - 1].block == segments[index].block:
        index -= 1
    return index


def percent_index(total: int, digit: int) -> int:
    """Where 0–9 go: 0%, 10%, … 90% of the way through."""
    return min(total - 1, total * digit // 10)


def _drain(events):
    while True:
        try:
            yield events.get_nowait()
        except queue.Empty:
            return
