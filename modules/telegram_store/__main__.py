from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .cli import main


def configure_logging(path: str | Path = "modules/telegram_store/logs/bot.log") -> Path:
    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_telegram_store_handler", False):
            root.removeHandler(handler)
            handler.close()
    handler = RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler._telegram_store_handler = True
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return log_path


def main_with_logging() -> None:
    configure_logging()
    main()


if __name__ == "__main__":
    main_with_logging()
