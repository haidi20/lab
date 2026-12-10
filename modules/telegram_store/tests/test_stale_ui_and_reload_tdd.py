from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from modules.telegram_store.bot import TelegramStoreBot, menu_keyboard
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.supervisor import Supervisor
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 995_001

LEGACY_MARKUP = {
    "inline_keyboard": [
        [
            {"text": "Lihat Produk", "callback_data": "/produk"},
            {"text": "Beli Produk", "callback_data": "/beli"},
        ],
        [{"text": "Cek Status", "callback_data": "/cekstatus"}],
    ]
}

class StaleUiAndReloadTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000)
        self.service = TelegramStoreService(self.provider)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.api_calls: list[tuple[str, dict[str, object]]] = []
        self.answered: list[str] = []
        self.api_error: Exception | None = None
        self.bot = self.make_bot()

    def make_bot(self) -> TelegramStoreBot:
        def api_call(method: str, payload: dict[str, object]) -> dict[str, object]:
            self.api_calls.append((method, payload))
            if self.api_error is not None:
                raise self.api_error
            return {"ok": True}

        return TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda query_id: self.answered.append(query_id),
            api_call=api_call,
            # Mirror the live sandbox deployment: the mode is locked.
            locked_mode=True,
        )

    def click(self, data: str, markup: dict[str, object] | None = LEGACY_MARKUP, message_id: int = 77) -> None:
        message: dict[str, object] = {"message_id": message_id, "chat": {"id": CHAT_ID}}
        if markup is not None:
            message["reply_markup"] = markup
        self.bot.handle_update(
            {"callback_query": {"id": f"cb-{len(self.sent)}", "data": data, "message": message}}
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def last_callbacks(self) -> list[str]:
        markup = self.sent[-1][2] or {}
        return [
            str(button["callback_data"])
            for row in markup.get("inline_keyboard", [])
            for button in row
        ]

    def edit_calls(self) -> list[dict[str, object]]:
        return [payload for method, payload in self.api_calls if method == "editMessageReplyMarkup"]

    def test_legacy_beli_button_refreshes_old_menu_and_does_not_order(self) -> None:
        self.click("/beli")

        edits = self.edit_calls()
        self.assertEqual(1, len(edits), self.api_calls)
        self.assertEqual(CHAT_ID, edits[0]["chat_id"])
        self.assertEqual(77, edits[0]["message_id"])
        refreshed = edits[0]["reply_markup"]
        callbacks = [
            button["callback_data"]
            for row in refreshed["inline_keyboard"]
            for button in row
        ]
        self.assertNotIn("/beli", callbacks)
        self.assertNotIn("/prod", callbacks)
        self.assertIn("/tambahsaldo", callbacks)
        self.assertEqual([], self.provider.created)
        self.assertIn("Menu bot sudah diperbarui", self.last_text())
        self.assertNotIn("/beli", self.last_callbacks())
        self.assertEqual(["cb-0"], self.answered)

    def test_stale_menu_on_start_callback_is_replaced(self) -> None:
        self.click("/start")

        edits = self.edit_calls()
        self.assertEqual(1, len(edits))
        self.assertIn("Selamat datang", self.last_text())
        self.assertNotIn("/beli", self.last_callbacks())

    def test_current_menu_callback_is_not_edited(self) -> None:
        self.click("/produk", markup=menu_keyboard(self.bot.locked_mode))

        self.assertEqual([], self.edit_calls())
        self.assertIn("<b>Daftar Produk</b>", self.last_text())

    def test_old_unlocked_menu_is_replaced_by_minimal_menu(self) -> None:
        unlocked_menu = {
            "inline_keyboard": [
                [{"text": "Mulai", "callback_data": "/start"}],
                [{"text": "Mode Transaksi", "callback_data": "/mode"},
                 {"text": "Prod", "callback_data": "/prod"},
                 {"text": "Sandbox", "callback_data": "/sandbox"}],
            ]
        }

        self.click("/mode", markup=unlocked_menu)

        edits = self.edit_calls()
        self.assertEqual(1, len(edits))
        callbacks = [
            button["callback_data"]
            for row in edits[0]["reply_markup"]["inline_keyboard"]
            for button in row
        ]
        self.assertNotIn("/prod", callbacks)
        self.assertNotIn("/mode", callbacks)
        self.assertEqual(["/produk", "/tambahsaldo"], callbacks)

    def test_deposit_bank_keyboard_is_not_treated_as_stale_menu(self) -> None:
        bank_markup = {
            "inline_keyboard": [[{"text": "Flip", "callback_data": "/bank 200000 Flip"}]]
        }

        self.click("/bank 200000 Flip", markup=bank_markup)

        self.assertEqual([], self.edit_calls())

    def test_legacy_beli_with_arguments_still_creates_order(self) -> None:
        self.click("/beli tsel10 081234554320", markup=None)

        self.assertEqual(1, len(self.provider.created))
        self.assertIn("Pesanan Dibuat", self.last_text())
        self.assertEqual([], self.edit_calls())

    def test_refresh_failure_does_not_block_new_menu(self) -> None:
        self.api_error = RuntimeError("edit not allowed")

        self.click("/beli")

        self.assertIn("Menu bot sudah diperbarui", self.last_text())
        self.assertIn("/tambahsaldo", self.last_callbacks())
        self.assertEqual(["cb-0"], self.answered)

    def test_bare_beli_message_points_to_current_menu(self) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/beli"}})

        self.assertIn("sudah dihapus", self.last_text())
        self.assertNotIn("/beli", self.last_callbacks())
        self.assertIn("/produk", self.last_callbacks())
        self.assertEqual([], self.provider.created)

    def run_bot(self, updates: list[object]) -> None:
        self.bot.set_bot_profile = lambda: None
        self.bot.set_my_commands = lambda: None
        responses = list(updates) + [KeyboardInterrupt()]

        def get_updates(offset: int = 0) -> list[dict[str, object]]:
            value = responses.pop(0)
            if isinstance(value, BaseException):
                raise value
            return value

        self.bot.get_updates = get_updates
        self.bot.run()

    def test_supervised_bot_exits_for_restart_when_code_changes(self) -> None:
        with patch.dict(
            os.environ,
            {"TELEGRAM_STORE_SUPERVISED": "1", "TELEGRAM_STORE_AUTO_RELOAD": "true"},
        ):
            with patch("modules.telegram_store.bot.code_stale", return_value=True):
                with self.assertRaises(SystemExit) as raised:
                    self.run_bot([[]])
        self.assertEqual(75, raised.exception.code)

    def test_unsupervised_bot_does_not_exit_on_code_change(self) -> None:
        with patch.dict(os.environ, {"TELEGRAM_STORE_SUPERVISED": ""}):
            with patch("modules.telegram_store.bot.code_stale", return_value=True):
                self.run_bot([[], KeyboardInterrupt()])

    def test_auto_reload_can_be_disabled(self) -> None:
        with patch.dict(
            os.environ,
            {"TELEGRAM_STORE_SUPERVISED": "1", "TELEGRAM_STORE_AUTO_RELOAD": "false"},
        ):
            with patch("modules.telegram_store.bot.code_stale", return_value=True):
                self.run_bot([[], KeyboardInterrupt()])

    def test_supervisor_restarts_on_reload_exit_without_using_restart_budget(self) -> None:
        waits = iter([75, 75, 75, 0])
        spawns: list[int] = []
        delays: list[float] = []

        class Process:
            def __init__(self, code: int) -> None:
                self.code = code

            def wait(self) -> int:
                return self.code

        def spawn(command: list[str]) -> Process:
            spawns.append(1)
            return Process(next(waits))

        Supervisor(["bot"], max_restarts=1).run(
            spawn=spawn,
            sleep=delays.append,
            restart_delay=1,
            healthy_seconds=3600,
        )

        self.assertEqual(4, len(spawns))
        self.assertEqual([], delays)

    def test_supervisor_marks_child_as_supervised(self) -> None:
        with patch("modules.telegram_store.supervisor.subprocess.Popen") as popen:
            popen.return_value = object()
            Supervisor(["python", "-m", "modules.telegram_store"])._spawn(
                ["python", "-m", "modules.telegram_store"]
            )

        _, kwargs = popen.call_args
        self.assertEqual("1", kwargs["env"]["TELEGRAM_STORE_SUPERVISED"])

if __name__ == "__main__":
    unittest.main()
