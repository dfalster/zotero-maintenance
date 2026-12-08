"""Credentials and settings.

Nothing secret lives in this repository. Values are read, in order of precedence, from:

1. environment variables ``ZOTERO_API_KEY``, ``ZOTERO_USER_ID``, ``ZOTERO_EMAIL``;
2. a TOML file at ``$ZOTERO_MAINTENANCE_CONFIG``, or by default
   ``~/.config/zotero-maintenance/config.toml``, with keys ``api_key``, ``user_id``, ``email``.

``user_id`` is optional: when it is missing it is looked up from the API key.
``email`` is optional and only used to join CrossRef's polite pool.
``elsevier_api_key`` (or ``ELSEVIER_API_KEY``) lets ``fill-abstracts`` ask ScienceDirect and
Scopus; entitlement comes from the institution's network, so run on campus or VPN.
``bibs`` is an optional list of local ``.bib`` files whose citation keys are kept in sync with
Zotero (``ZOTERO_BIBS`` holds a colon-separated list).
"""

from __future__ import annotations

import os
import stat
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG = Path.home() / ".config" / "zotero-maintenance" / "config.toml"


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    api_key: str
    user_id: int | None = None
    email: str | None = None
    bibs: tuple[Path, ...] = ()
    elsevier_api_key: str | None = None

    def __repr__(self) -> str:  # never print the key
        return f"Config(api_key='***', user_id={self.user_id!r}, email={self.email!r})"


def config_path() -> Path:
    return Path(os.environ.get("ZOTERO_MAINTENANCE_CONFIG", DEFAULT_CONFIG)).expanduser()


def _read_file(path: Path) -> dict:
    if not path.exists():
        return {}
    mode = path.stat().st_mode
    if mode & (stat.S_IRGRP | stat.S_IROTH):
        print(
            f"warning: {path} is readable by other users; run: chmod 600 '{path}'",
            file=sys.stderr,
        )
    with path.open("rb") as f:
        return tomllib.load(f)


def load_config() -> Config:
    path = config_path()
    file_values = _read_file(path)

    api_key = os.environ.get("ZOTERO_API_KEY") or file_values.get("api_key")
    user_id = os.environ.get("ZOTERO_USER_ID") or file_values.get("user_id")
    email = os.environ.get("ZOTERO_EMAIL") or file_values.get("email")

    if not api_key:
        raise ConfigError(
            "No Zotero API key found. Set ZOTERO_API_KEY, or create "
            f'{path} containing\n\n    api_key = "..."\n    email = "you@example.org"\n\n'
            "Make a key at https://www.zotero.org/settings/keys (library read/write)."
        )
    env_bibs = [b for b in os.environ.get("ZOTERO_BIBS", "").split(":") if b]
    bibs = env_bibs or list(file_values.get("bibs", []))
    return Config(
        elsevier_api_key=(
            os.environ.get("ELSEVIER_API_KEY") or file_values.get("elsevier_api_key") or None
        ),
        bibs=tuple(Path(b).expanduser() for b in bibs),
        api_key=str(api_key).strip(),
        user_id=int(user_id) if user_id else None,
        email=str(email).strip() if email else None,
    )
