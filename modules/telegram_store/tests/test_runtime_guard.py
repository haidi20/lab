from __future__ import annotations

import hashlib
import io
import logging
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from modules.telegram_store import __main__ as bot_main
from modules.telegram_store import runtime
from modules.telegram_store.__main__ import configure_logging as real_configure_logging


def close_telegram_log_handlers() -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_telegram_store_handler", False):
            root.removeHandler(handler)
            handler.close()

LAUNCHER_PATH = Path("modules/telegram_store/bin/telegram-bot-service.cmd")


class LauncherContractTests(unittest.TestCase):
    def test_launcher_never_writes_stdout_to_app_log(self) -> None:
        script = LAUNCHER_PATH.read_text(encoding="utf-8")
        redirect_lines = [line for line in script.splitlines() if ">>" in line]
        self.assertTrue(redirect_lines)
        for line in redirect_lines:
            self.assertNotIn("bot.log", line.lower())

    def test_launcher_redirects_stdout_to_dedicated_file(self) -> None:
        script = LAUNCHER_PATH.read_text(encoding="utf-8")
        self.assertIn("supervisor.out.log", script)


class InstanceLockTests(unittest.TestCase):
    def test_second_instance_cannot_hold_lock(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bot.lock"
            first = runtime.acquire_instance_lock(path)
            self.assertIsNotNone(first)
            try:
                self.assertIsNone(runtime.acquire_instance_lock(path))
            finally:
                runtime.release_instance_lock(first)
            third = runtime.acquire_instance_lock(path)
            self.assertIsNotNone(third)
            runtime.release_instance_lock(third)


class RuntimeFingerprintTests(unittest.TestCase):
    def test_package_fingerprint_is_stable_across_repeated_calls(self) -> None:
        self.assertEqual(runtime.code_fingerprint(), runtime.code_fingerprint())

    def test_fingerprint_tracks_package_source_content(self) -> None:
        sources = sorted(runtime.BOT_MODULE_PATH.parent.glob("*.py"))
        digest = hashlib.sha256()
        for source in sources:
            digest.update(source.name.encode("utf-8"))
            digest.update(source.read_bytes())
        expected = digest.hexdigest()[:12]
        self.assertEqual(expected, runtime.code_fingerprint())

    @patch.object(bot_main, "configure_logging", real_configure_logging)
    def test_entrypoint_logs_fingerprint_and_starts_bot(self) -> None:
        self.addCleanup(close_telegram_log_handlers)
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "bot.log"
            calls: list[str] = []
            bot_main.main_with_logging(
                log_path=log_path,
                lock_path=Path(directory) / "bot.lock",
                bot_main=lambda: calls.append("run"),
            )
            close_telegram_log_handlers()
            logged = log_path.read_text(encoding="utf-8")
        self.assertEqual(["run"], calls)
        self.assertIn(runtime.code_fingerprint(), logged)

    @patch.object(bot_main, "configure_logging", real_configure_logging)
    def test_entrypoint_refuses_second_instance_and_reports_reason(self) -> None:
        self.addCleanup(close_telegram_log_handlers)
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "bot.log"
            lock_path = Path(directory) / "bot.lock"
            calls: list[str] = []
            output = io.StringIO()
            holder = runtime.acquire_instance_lock(lock_path)
            try:
                with redirect_stdout(output):
                    bot_main.main_with_logging(
                        log_path=log_path,
                        lock_path=lock_path,
                        bot_main=lambda: calls.append("run"),
                    )
            finally:
                runtime.release_instance_lock(holder)
            close_telegram_log_handlers()
        self.assertEqual([], calls)
        self.assertIn("already running", output.getvalue())
        self.assertFalse(log_path.exists())


if __name__ == "__main__":
    unittest.main()
