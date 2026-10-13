"""Settings: built-in defaults < config.toml < command-line flags (or Neovim opts)."""

import tomllib
from dataclasses import dataclass, fields, replace
from pathlib import Path

import platformdirs

MODELS = ("small", "full")
SPEEDS = (0.5, 2.0)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    voice: str = "af_heart"
    speed: float = 1.0
    model: str = "small"


def config_path() -> Path:
    return platformdirs.user_config_path("simple-file-tts", appauthor=False) / "config.toml"


def load(**overrides) -> Config:
    """Defaults, then the config file if there is one, then any overrides that aren't None."""
    config = Config()
    path = config_path()
    if path.exists():
        try:
            with path.open("rb") as f:
                config = _apply(config, tomllib.load(f), str(path))
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: {e}") from None
    return _apply(config, {k: v for k, v in overrides.items() if v is not None}, "options")


def _apply(config: Config, values: dict, source: str) -> Config:
    known = {f.name for f in fields(Config)}
    if unknown := set(values) - known:
        raise ConfigError(f"{source}: unknown setting {min(unknown)!r} (known: {', '.join(sorted(known))})")
    config = replace(config, **values)
    if not isinstance(config.speed, int | float) or not SPEEDS[0] <= config.speed <= SPEEDS[1]:
        raise ConfigError(f"{source}: speed must be a number from {SPEEDS[0]} to {SPEEDS[1]}")
    if config.model not in MODELS:
        raise ConfigError(f"{source}: model must be one of {', '.join(MODELS)}")
    if not isinstance(config.voice, str):
        raise ConfigError(f"{source}: voice must be a name like 'af_heart' (see --list-voices)")
    return replace(config, speed=float(config.speed))
