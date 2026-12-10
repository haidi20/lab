from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from modules.telegram_store import mode as mode_module
from modules.telegram_store.mode import (
    ModeConfigError,
    read_env_mode,
    request_reload,
    update_env_mode,
    wait_for_bot_mode,
)
from modules.telegram_store.runtime import reload_requested

BASE_ENV = """# konfigurasi toko
TELEGRAM_BOT_TOKEN=token-abc
DIGIFLAZZ_USERNAME=production-user
DIGIFLAZZ_API_KEY=production-key
DIGIFLAZZ_DEVELOPMENT_KEY=development-key
DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user
DIGIFLAZZ_TESTING=true
STORE_MARKUP_PERCENT=5
"""


class EnvModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.env_path = Path(self.directory.name) / ".env"
        self.env_path.write_text(BASE_ENV, encoding="utf-8")

    def test_read_env_mode_reports_sandbox(self) -> None:
        self.assertEqual("sandbox", read_env_mode(self.env_path))

    def test_read_env_mode_reports_prod_when_testing_false(self) -> None:
        self.env_path.write_text(
            BASE_ENV.replace("DIGIFLAZZ_TESTING=true", "DIGIFLAZZ_TESTING=false"),
            encoding="utf-8",
        )

        self.assertEqual("prod", read_env_mode(self.env_path))

    def test_read_env_mode_defaults_to_prod_when_key_missing(self) -> None:
        self.env_path.write_text("TELEGRAM_BOT_TOKEN=token-abc\n", encoding="utf-8")

        self.assertEqual("prod", read_env_mode(self.env_path))

    def test_update_env_mode_switches_to_prod_and_keeps_other_lines(self) -> None:
        update_env_mode(self.env_path, "prod")

        text = self.env_path.read_text(encoding="utf-8")
        self.assertIn("DIGIFLAZZ_TESTING=false", text)
        self.assertIn("# konfigurasi toko", text)
        self.assertIn("STORE_MARKUP_PERCENT=5", text)
        self.assertEqual(1, text.count("DIGIFLAZZ_TESTING="))

    def test_update_env_mode_switches_to_sandbox(self) -> None:
        update_env_mode(self.env_path, "prod")
        update_env_mode(self.env_path, "sandbox")

        self.assertEqual("sandbox", read_env_mode(self.env_path))

    def test_update_env_mode_adds_key_when_missing(self) -> None:
        self.env_path.write_text("TELEGRAM_BOT_TOKEN=token-abc", encoding="utf-8")

        update_env_mode(self.env_path, "sandbox")

        text = self.env_path.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("\n"))
        self.assertIn("DIGIFLAZZ_TESTING=true", text)
        self.assertIn("TELEGRAM_BOT_TOKEN=token-abc", text)

    def test_update_env_mode_collapses_duplicate_keys(self) -> None:
        self.env_path.write_text(
            "DIGIFLAZZ_TESTING=true\nDIGIFLAZZ_TESTING=false\n", encoding="utf-8"
        )

        update_env_mode(self.env_path, "sandbox")

        text = self.env_path.read_text(encoding="utf-8")
        self.assertEqual(1, text.count("DIGIFLAZZ_TESTING="))
        self.assertIn("DIGIFLAZZ_TESTING=true", text)

    def test_update_env_mode_rejects_unknown_mode(self) -> None:
        with self.assertRaises(ModeConfigError):
            update_env_mode(self.env_path, "staging")

    def test_switch_to_sandbox_requires_development_credentials(self) -> None:
        self.env_path.write_text(
            "TELEGRAM_BOT_TOKEN=token-abc\nDIGIFLAZZ_USERNAME=u\nDIGIFLAZZ_API_KEY=k\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(ModeConfigError, "DIGIFLAZZ_DEVELOPMENT_KEY"):
            mode_module.switch_mode(self.env_path, "sandbox", confirm=lambda: True)

    def test_switch_to_prod_requires_production_credentials(self) -> None:
        self.env_path.write_text(
            "TELEGRAM_BOT_TOKEN=token-abc\nDIGIFLAZZ_TESTING=true\n", encoding="utf-8"
        )

        with self.assertRaisesRegex(ModeConfigError, "DIGIFLAZZ_API_KEY"):
            mode_module.switch_mode(self.env_path, "prod", confirm=lambda: True)

    def test_switch_to_prod_asks_for_confirmation(self) -> None:
        asked: list[str] = []

        def confirm(prompt: str) -> bool:
            asked.append(prompt)
            return False

        switched = mode_module.switch_mode(self.env_path, "prod", confirm=confirm)

        self.assertFalse(switched)
        self.assertEqual("sandbox", read_env_mode(self.env_path))
        self.assertTrue(asked)

    def test_switch_to_sandbox_does_not_ask_for_confirmation(self) -> None:
        self.env_path.write_text(
            BASE_ENV.replace("DIGIFLAZZ_TESTING=true", "DIGIFLAZZ_TESTING=false"),
            encoding="utf-8",
        )

        def confirm(prompt: str) -> bool:
            raise AssertionError("sandbox tidak perlu konfirmasi")

        self.assertTrue(mode_module.switch_mode(self.env_path, "sandbox", confirm=confirm))
        self.assertEqual("sandbox", read_env_mode(self.env_path))


class ReloadRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.reload_path = Path(self.directory.name) / "data" / "reload.request"

    def test_request_reload_writes_marker(self) -> None:
        path = request_reload(self.reload_path, note="prod")

        self.assertTrue(path.exists())
        self.assertIn("prod", path.read_text(encoding="utf-8"))
        self.assertTrue(reload_requested(self.reload_path))

    def test_reload_requested_consumes_marker(self) -> None:
        request_reload(self.reload_path)

        self.assertTrue(reload_requested(self.reload_path))
        self.assertFalse(self.reload_path.exists())
        self.assertFalse(reload_requested(self.reload_path))

    def test_reload_requested_false_when_missing(self) -> None:
        self.assertFalse(reload_requested(self.reload_path))

    def test_wait_for_bot_mode_detects_restart_line(self) -> None:
        log_path = Path(self.directory.name) / "bot.log"
        log_path.write_text(
            "[2026-12-10 10:00:00,000] INFO bot mode=sandbox\n", encoding="utf-8"
        )
        offset = log_path.stat().st_size
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write("[2026-12-10 10:00:05,000] INFO bot mode=prod\n")

        self.assertTrue(
            wait_for_bot_mode(
                log_path, "prod", timeout=0.5, offset=offset, poll_interval=0.01
            )
        )

    def test_wait_for_bot_mode_times_out_without_new_line(self) -> None:
        log_path = Path(self.directory.name) / "bot.log"
        log_path.write_text(
            "[2026-12-10 10:00:00,000] INFO bot mode=sandbox\n", encoding="utf-8"
        )

        self.assertFalse(
            wait_for_bot_mode(log_path, "prod", timeout=0.05, poll_interval=0.01)
        )


class ModeCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.env_path = Path(self.directory.name) / ".env"
        self.env_path.write_text(BASE_ENV, encoding="utf-8")
        self.reload_path = Path(self.directory.name) / "reload.request"

    def run_cli(self, *args: str) -> tuple[int, str]:
        output = io.StringIO()
        with redirect_stdout(output):
            code = mode_module.main(
                list(args),
                env_path=self.env_path,
                reload_path=self.reload_path,
                confirm=lambda prompt: True,
                wait=False,
            )
        return code, output.getvalue()

    def test_status_prints_current_mode(self) -> None:
        code, output = self.run_cli("status")

        self.assertEqual(0, code)
        self.assertIn("sandbox", output)
        self.assertIn("DIGIFLAZZ_TESTING=true", output)

    def test_cli_switch_to_prod_writes_env_and_requests_reload(self) -> None:
        code, output = self.run_cli("prod")

        self.assertEqual(0, code)
        self.assertEqual("prod", read_env_mode(self.env_path))
        self.assertTrue(self.reload_path.exists())
        self.assertIn("restart", output.lower())

    def test_cli_switch_to_sandbox(self) -> None:
        self.env_path.write_text(
            BASE_ENV.replace("DIGIFLAZZ_TESTING=true", "DIGIFLAZZ_TESTING=false"),
            encoding="utf-8",
        )

        code, _ = self.run_cli("sandbox")

        self.assertEqual(0, code)
        self.assertEqual("sandbox", read_env_mode(self.env_path))

    def test_cli_without_command_shows_status(self) -> None:
        code, output = self.run_cli()

        self.assertEqual(0, code)
        self.assertIn("sandbox", output)


class BotReloadTests(unittest.TestCase):
    def make_bot(self):
        from modules.telegram_store.bot import TelegramStoreBot
        from modules.telegram_store.service import TelegramStoreService
        from modules.telegram_store.tests.helpers import ScriptedProvider, product

        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        return TelegramStoreBot(
            token="token",
            service=TelegramStoreService(provider),
            send_message=lambda chat_id, text, reply_markup=None: None,
            answer_callback_query=lambda callback_query_id: None,
        )

    def run_bot(self, bot) -> None:
        bot.set_bot_profile = lambda: None
        bot.set_my_commands = lambda: None
        responses = [KeyboardInterrupt()]

        def get_updates(offset: int = 0):
            raise responses.pop(0)

        bot.get_updates = get_updates
        bot.run()

    def test_supervised_bot_exits_when_reload_requested(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            reload_path = Path(directory) / "reload.request"
            request_reload(reload_path)
            bot = self.make_bot()
            with patch.dict(
                os.environ,
                {
                    "TELEGRAM_STORE_SUPERVISED": "1",
                    "TELEGRAM_STORE_AUTO_RELOAD": "true",
                },
            ):
                with patch(
                    "modules.telegram_store.runtime.DEFAULT_RELOAD_PATH", reload_path
                ):
                    with self.assertRaises(SystemExit) as raised:
                        self.run_bot(bot)
            self.assertEqual(75, raised.exception.code)
            self.assertFalse(reload_path.exists())

    def test_unsupervised_bot_consumes_request_without_exit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            reload_path = Path(directory) / "reload.request"
            request_reload(reload_path)
            bot = self.make_bot()
            with patch.dict(os.environ, {"TELEGRAM_STORE_SUPERVISED": ""}):
                with patch(
                    "modules.telegram_store.runtime.DEFAULT_RELOAD_PATH", reload_path
                ):
                    self.run_bot(bot)
            self.assertFalse(reload_path.exists())

    def test_bot_without_reload_request_keeps_running(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            reload_path = Path(directory) / "reload.request"
            bot = self.make_bot()
            with patch.dict(
                os.environ,
                {
                    "TELEGRAM_STORE_SUPERVISED": "1",
                    "TELEGRAM_STORE_AUTO_RELOAD": "true",
                },
            ):
                with patch(
                    "modules.telegram_store.runtime.DEFAULT_RELOAD_PATH", reload_path
                ):
                    self.run_bot(bot)


class EnvFilePrecedenceTests(unittest.TestCase):
    def test_env_file_mode_wins_over_stale_process_env(self) -> None:
        from modules.telegram_store.cli import build_bot_from_env

        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text(BASE_ENV, encoding="utf-8")
            with patch.dict(os.environ, {"DIGIFLAZZ_TESTING": "false"}):
                bot = build_bot_from_env(env_path=env_path)

        self.assertEqual("sandbox", bot.mode)
        self.assertTrue(bot.service.testing)


if __name__ == "__main__":
    unittest.main()
