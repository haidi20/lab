from __future__ import annotations

import unittest

from modules.telegram_store.bot import BOT_COMMANDS, TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.test_telegram_store import FakeDigiflazz

CHAT_ID = 960_001


class TambahSaldoMenuTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=TelegramStoreService(FakeDigiflazz()),
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def click(self, data: str) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": "callback-1",
                    "data": data,
                    "message": {"chat": {"id": CHAT_ID}},
                }
            }
        )

    def menu_buttons(self) -> dict[str, str]:
        markup = self.sent[-1][2] or {}
        return {
            str(button["text"]): str(button["callback_data"])
            for row in markup.get("inline_keyboard", [])
            for button in row
        }

    def test_main_menu_shows_tambah_saldo_button(self) -> None:
        self.send("/start")

        buttons = self.menu_buttons()
        self.assertEqual("/tambahsaldo", buttons.get("Tambah Saldo"))
        self.assertNotIn("Isi Saldo", buttons)

    def test_slash_menu_registers_tambah_saldo(self) -> None:
        commands = {item["command"]: item["description"] for item in BOT_COMMANDS}

        self.assertEqual("Tambah saldo", commands.get("tambahsaldo"))
        self.assertNotIn("saldo", commands)

    def test_tambah_saldo_command_shows_menu(self) -> None:
        self.send("/tambahsaldo")

        self.assertIn("<b>Tambah Saldo</b>", self.sent[0][1])
        self.assertIn("Saldo saat ini", self.sent[0][1])

    def test_main_menu_button_opens_tambah_saldo_menu(self) -> None:
        self.click("/tambahsaldo")

        self.assertIn("<b>Tambah Saldo</b>", self.sent[-1][1])
        callbacks = [
            str(button["callback_data"])
            for row in (self.sent[-1][2] or {}).get("inline_keyboard", [])
            for button in row
        ]
        self.assertIn("/isidaldo 200000", callbacks)

    def test_legacy_saldo_command_still_opens_menu(self) -> None:
        self.send("/saldo")

        self.assertIn("<b>Tambah Saldo</b>", self.sent[0][1])


if __name__ == "__main__":
    unittest.main()
