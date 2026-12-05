from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.telegram_store import __main__ as bot_main


def close_telegram_log_handlers() -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_telegram_store_handler", False):
            root.removeHandler(handler)
            handler.close()


class LoggingResilienceTests(unittest.TestCase):
    def setUp(self) -> None:
        close_telegram_log_handlers()
        self.addCleanup(close_telegram_log_handlers)

    def test_locked_log_file_falls_back_and_keeps_logging(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / 'logs' / 'bot.log'
            original = bot_main.RotatingFileHandler
            attempts: list[str] = []

            def flaky_handler(filename, *args, **kwargs):
                attempts.append(str(filename))
                if len(attempts) == 1:
                    raise PermissionError(13, "Permission denied", str(filename))
                return original(filename, *args, **kwargs)

            with patch.object(bot_main, "RotatingFileHandler", flaky_handler):
                result = bot_main.configure_logging(log_path)
            logging.getLogger().warning('masih hidup setelah fallback')
            close_telegram_log_handlers()
            written = Path(result).read_text(encoding='utf-8')
        self.assertEqual(str(log_path), attempts[0])
        self.assertNotEqual(log_path, Path(result))
        self.assertIn('masih hidup setelah fallback', written)

    def test_unwritable_log_target_never_raises(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / 'logs' / 'bot.log'

            def broken_handler(*args, **kwargs):
                raise OSError(28, "No space left on device")

            with patch.object(bot_main, "RotatingFileHandler", broken_handler):
                result = bot_main.configure_logging(log_path)

        self.assertEqual(log_path, Path(result))
        logging.getLogger().info('masih boleh log walau tidak ada file')


if __name__ == "__main__":
    unittest.main()
