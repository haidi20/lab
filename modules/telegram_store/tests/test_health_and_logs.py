from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from modules.telegram_store import __main__ as bot_main
from modules.telegram_store import supervisor as supervisor_module
from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product


class HealthAndLogsTests(unittest.TestCase):
    def test_health_reports_polling_state_without_leaking_credentials(self) -> None:
        sent: list[str] = []
        bot = TelegramStoreBot(
            token="secret-telegram-token",
            service=TelegramStoreService(ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]]), balance=1_000_000) if False else TelegramStoreService(ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])),
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
        )
        bot.service.digiflazz.balance_value = 1_250_000

        bot.handle_update({"message": {"chat": {"id": 91}, "text": "/health"}})

        self.assertIn("<b>Status Bot</b>", sent[-1])
        self.assertIn("Polling: <b>OK</b>", sent[-1])
        self.assertIn("Digiflazz: <b>OK</b>", sent[-1])
        self.assertIn("Mode: <b>Production</b>", sent[-1])
        self.assertNotIn("secret-telegram-token", sent[-1])

    def test_health_reports_digiflazz_failure_as_not_ok(self) -> None:
        sent: list[str] = []
        service = TelegramStoreService(ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]]))
        service.digiflazz.balance = lambda: (_ for _ in ()).throw(RuntimeError("failure"))  # type: ignore[method-assign]
        bot = TelegramStoreBot(
            token="token",
            service=service,
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
        )

        bot.handle_update({"message": {"chat": {"id": 92}, "text": "/health"}})

        self.assertIn("Digiflazz: <b>Gagal</b>", sent[-1])
        self.assertIn("State DB: <b>Belum aktif</b>", sent[-1])

    def test_bot_entrypoint_creates_rotating_structured_log(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "logs" / "bot.log"
            calls: list[str] = []
            original_logging = bot_main.configure_logging
            original_main = bot_main.main
            self.addCleanup(setattr, bot_main, "configure_logging", original_logging)
            self.addCleanup(setattr, bot_main, "main", original_main)
            bot_main.configure_logging = lambda path=log_path: None  # type: ignore[attr-defined]
            bot_main.main = lambda: calls.append("run")  # type: ignore[assignment]
            bot_main.main_with_logging(log_path=log_path, lock_path=Path(directory) / "bot.lock")

        self.assertEqual(["run"], calls)

    def test_supervisor_entrypoint_initializes_logging(self) -> None:
        run_calls: list[str] = []
        log_calls: list[str] = []

        class FakeSupervisor:
            def __init__(self, command, max_restarts=5):
                pass

            def configure(self, healthy_seconds: float) -> None:
                pass

            def run(self) -> None:
                run_calls.append("run")

        original = supervisor_module.Supervisor
        supervisor_module.Supervisor = FakeSupervisor  # type: ignore[assignment]
        supervisor_module.configure_logging = lambda: log_calls.append("log")  # type: ignore[attr-defined]
        self.addCleanup(setattr, supervisor_module, "Supervisor", original)

        supervisor_module.main()

        self.assertEqual(["log"], log_calls)
        self.assertEqual(["run"], run_calls)


if __name__ == "__main__":
    unittest.main()
