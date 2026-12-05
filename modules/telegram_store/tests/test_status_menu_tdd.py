from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.test_telegram_store import FakeDigiflazz

CHAT_ID = 930_001
OTHER_CHAT_ID = 930_002
CUSTOMER_NO = "081234554320"


class StatusMenuTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = FakeDigiflazz(balance=1_000_000)
        self.service = TelegramStoreService(
            self.provider,
            orders=self.store,
            markup_percent=10,
        )
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = self.make_bot()

    def make_bot(self) -> TelegramStoreBot:
        return TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
        )

    def send(self, text: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update({"message": {"chat": {"id": chat_id}, "text": text}})

    def click(self, data: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": "callback-1",
                    "data": data,
                    "message": {"chat": {"id": chat_id}},
                }
            }
        )

    def last_message(self) -> tuple[str, dict[str, object] | None]:
        _, text, markup = self.sent[-1]
        return text, markup

    def place_order(self, chat_id: int = CHAT_ID) -> str:
        self.send(f"/beli BRIZZI5 {CUSTOMER_NO}", chat_id=chat_id)
        text, _ = self.last_message()
        self.assertIn("Pesanan Dibuat", text)
        return text.split("Invoice: <code>", 1)[1].split("</code>", 1)[0]

    def test_menu_without_history_asks_for_invoice(self) -> None:
        self.send("/cekstatus")
        text, _ = self.last_message()
        self.assertIn("Belum ada transaksi", text)
        self.assertIn("/status", text)

    def test_menu_shows_last_transaction_for_chat(self) -> None:
        invoice = self.place_order()
        self.provider.status_responses = [{"status": "Sukses", "message": "Transaksi berhasil"}]
        self.send("/cekstatus")
        text, markup = self.last_message()
        self.assertIn("Status Transaksi", text)
        self.assertIn(invoice, text)
        self.assertIn("Status: <b>Sukses</b>", text)
        callbacks = [
            str(button["callback_data"])
            for row in (markup or {}).get("inline_keyboard", [])
            for button in row
        ]
        self.assertIn(f"/status {invoice}", callbacks)

    def test_menu_does_not_leak_other_chat_transaction(self) -> None:
        self.place_order()
        self.send("/cekstatus", chat_id=OTHER_CHAT_ID)
        text, _ = self.last_message()
        self.assertIn("Belum ada transaksi", text)
        self.assertNotIn("HN-", text)

    def test_refresh_button_rechecks_transaction_status(self) -> None:
        invoice = self.place_order()
        self.provider.status_responses = [{"status": "Sukses", "message": "Transaksi berhasil"}]
        self.click(f"/status {invoice}")
        text, _ = self.last_message()
        self.assertIn("Status Transaksi", text)
        self.assertIn("Status: <b>Sukses</b>", text)

    def test_last_transaction_survives_bot_restart(self) -> None:
        invoice = self.place_order()
        restarted_bot = self.make_bot()
        self.bot = restarted_bot
        self.provider.status_responses = [{"status": "Sukses", "message": "Transaksi berhasil"}]
        self.send("/cekstatus")
        text, _ = self.last_message()
        self.assertIn(invoice, text)
        self.assertIn("Status Transaksi", text)


if __name__ == "__main__":
    unittest.main()
