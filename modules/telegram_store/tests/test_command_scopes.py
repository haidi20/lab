from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from modules.telegram_store.bot import BOT_COMMANDS, TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.test_telegram_store import FakeDigiflazz, FakeResponse

EXPECTED_SCOPES = (
    {"type": "default"},
    {"type": "all_private_chats"},
    {"type": "all_group_chats"},
)


class CommandScopeRegistrationTests(unittest.TestCase):
    """Menu slash command harus didaftarkan ke semua scope Telegram.

    Regresi: bot hanya memanggil setMyCommands tanpa scope, sehingga scope
    `all_private_chats`/`all_group_chats` yang tersimpan dari versi lama
    (masih berisi `beli`, tanpa `tambahsaldo`) terus dipakai Telegram dan
    menutupi scope `default`.
    """

    def setUp(self) -> None:
        self.bot = TelegramStoreBot(
            token="token",
            service=TelegramStoreService(FakeDigiflazz()),
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: None,
        )

    def _captured_requests(self) -> list[dict[str, object]]:
        with patch("modules.telegram_store.bot.urllib.request.urlopen") as fake_urlopen:
            fake_urlopen.return_value = FakeResponse(b'{"ok": true}')
            self.bot.set_my_commands()

        return [
            {
                "url": call.args[0].full_url,
                "body": json.loads(call.args[0].data.decode("utf-8")),
            }
            for call in fake_urlopen.call_args_list
        ]

    def test_registers_commands_for_every_scope(self) -> None:
        requests = self._captured_requests()

        self.assertTrue(requests, "set_my_commands tidak mengirim request apa pun")
        for request in requests:
            self.assertIn("/setMyCommands", request["url"])

        scopes = [request["body"].get("scope") for request in requests]
        for expected in EXPECTED_SCOPES:
            self.assertIn(expected, scopes, f"scope {expected} tidak didaftarkan")

    def test_every_scope_gets_current_menu_without_beli(self) -> None:
        requests = self._captured_requests()
        commands = [item["command"] for item in BOT_COMMANDS]

        self.assertIn("tambahsaldo", commands)
        self.assertNotIn("beli", commands)

        for request in requests:
            registered = [item["command"] for item in request["body"]["commands"]]
            self.assertIn("tambahsaldo", registered)
            self.assertNotIn("beli", registered)

    def test_one_failing_scope_does_not_skip_the_others(self) -> None:
        calls: list[str] = []

        def failing_urlopen(request, timeout=30):
            body = json.loads(request.data.decode("utf-8"))
            calls.append(body["scope"]["type"])
            if body["scope"]["type"] == "all_private_chats":
                raise OSError("telegram down")
            return FakeResponse(b'{"ok": true}')

        with patch("modules.telegram_store.bot.urllib.request.urlopen", failing_urlopen):
            with self.assertRaises(OSError):
                self.bot.set_my_commands()

        self.assertEqual(
            ["default", "all_private_chats", "all_group_chats"], calls
        )


if __name__ == "__main__":
    unittest.main()
