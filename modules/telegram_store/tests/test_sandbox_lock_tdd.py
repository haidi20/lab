from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from modules.telegram_store.bot import MENU_KEYBOARD, TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product
from modules.telegram_store.tests.test_telegram_store import FakeResponse

CHAT_ID = 991_001

class LockedModeProvider(ScriptedProvider):
    def __init__(self) -> None:
        super().__init__([[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000)
        self.mode_calls: list[str] = []

    def set_mode(self, mode: str) -> None:
        self.mode_calls.append(mode)

class SandboxLockTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = LockedModeProvider()
        self.service = TelegramStoreService(self.provider)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = self.make_bot(locked=True)

    def make_bot(self, mode: str = "sandbox", locked: bool = True) -> TelegramStoreBot:
        return TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
            mode=mode,
            locked_mode=locked,
        )

    def click(self, data: str) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"chat": {"id": CHAT_ID}},
                }
            }
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def buttons(self) -> dict[str, str]:
        markup = self.sent[-1][2] or {}
        return {
            str(button["text"]): str(button["callback_data"])
            for row in markup.get("inline_keyboard", [])
            for button in row
        }

    def test_locked_sandbox_rejects_prod_switch(self) -> None:
        self.click("/prod")

        self.assertIn("dikunci", self.last_text().lower())
        self.assertEqual("sandbox", self.bot.mode)
        self.assertNotIn("prod", self.provider.mode_calls)

    def test_locked_sandbox_hides_prod_button(self) -> None:
        self.click("/start")

        buttons = self.buttons()
        self.assertNotIn("Prod", buttons)
        self.assertNotIn("Sandbox", buttons)
        self.assertEqual("/produk", buttons.get("Daftar Produk"))
        self.assertEqual("/tambahsaldo", buttons.get("Tambah Saldo"))

    def test_locked_sandbox_command_list_omits_prod(self) -> None:
        with patch("modules.telegram_store.bot.urllib.request.urlopen") as fake_urlopen:
            fake_urlopen.return_value = FakeResponse(b'{"ok": true}')
            self.bot.set_my_commands()

        bodies = [
            json.loads(call.args[0].data.decode("utf-8"))
            for call in fake_urlopen.call_args_list
        ]
        commands = [item["command"] for body in bodies for item in body["commands"]]
        self.assertIn("tambahsaldo", commands)
        self.assertNotIn("sandbox", commands)
        self.assertNotIn("prod", commands)

    def test_unlocked_bot_still_allows_prod(self) -> None:
        bot = self.make_bot(mode="sandbox", locked=False)
        self.bot = bot

        self.click("/prod")

        self.assertEqual("prod", self.bot.mode)
        self.assertIn("prod", self.provider.mode_calls)

    def test_locked_mode_does_not_block_sandbox_command(self) -> None:
        self.click("/sandbox")

        self.assertIn("Mode Sandbox aktif", self.last_text())
        self.assertEqual("sandbox", self.bot.mode)

    def test_module_menu_keyboard_has_no_mode_entries(self) -> None:
        self.click("/start")

        labels = [
            str(button["text"])
            for row in MENU_KEYBOARD["inline_keyboard"]
            for button in row
        ]
        self.assertEqual(["Daftar Produk", "Tambah Saldo"], labels)
        self.assertNotIn("Prod", labels)
        self.assertNotIn("Sandbox", labels)

if __name__ == "__main__":
    unittest.main()
