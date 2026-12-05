from __future__ import annotations

import logging
import os
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .cli import main
from .runtime import (
    DEFAULT_LOCK_PATH,
    DEFAULT_LOG_PATH,
    acquire_instance_lock,
    code_fingerprint,
    release_instance_lock,
)


def _open_log_handler(path: Path) -> RotatingFileHandler:
    return RotatingFileHandler(
        path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )


def configure_logging(path: str | Path = DEFAULT_LOG_PATH) -> Path:
    log_path = Path(path)
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_telegram_store_handler", False):
            root.removeHandler(handler)
            handler.close()
    for candidate in (log_path, log_path.with_name(log_path.name + ".fallback")):
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            handler = _open_log_handler(candidate)
        except OSError as error:
            print(f"Log file unusable at {candidate}: {error}", flush=True)
            continue
        handler._telegram_store_handler = True
        handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(message)s"))
        root.addHandler(handler)
        root.setLevel(logging.INFO)
        return candidate
    null_handler = logging.NullHandler()
    null_handler._telegram_store_handler = True
    root.addHandler(null_handler)
    root.setLevel(logging.INFO)
    return log_path


def main_with_logging(
    log_path: str | Path | None = None,
    lock_path: str | Path | None = None,
    bot_main: Callable[[], None] | None = None,
) -> None:
    lock = acquire_instance_lock(lock_path or DEFAULT_LOCK_PATH)
    if lock is None:
        print("bot instance already running; exiting", flush=True)
        return
    try:
        configure_logging(log_path or DEFAULT_LOG_PATH)
        logging.info("bot start fingerprint=%s pid=%s", code_fingerprint(), os.getpid())
        runner = bot_main or main
        runner()
    finally:
        release_instance_lock(lock)


if __name__ == "__main__":
    main_with_logging()
