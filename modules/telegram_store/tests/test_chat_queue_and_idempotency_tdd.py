from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore

CHAT_ID = 882_001

class DepositProvider:
    def __init__(self, balance: int = 1_000_000) -> None:
        self.balance_value = balance
        self.balance_delay = 0.0
        self.tickets: list[tuple[int, str, str]] = []

    def balance(self) -> int:
        if self.balance_delay:
            time.sleep(self.balance_delay)
        return self.balance_value

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.tickets.append((amount, bank, owner_name))
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount,
            "notes": f"DEP-{len(self.tickets)}",
        }

class ChatQueueAndIdempotencyTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = DepositProvider()
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[str] = []
        self.bot = self.make_bot()

    def make_bot(self, **kwargs) -> TelegramStoreBot:
        return TelegramStoreBot(
            token="token",
            service=self.service,
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
            **kwargs,
        )

    def send(self, text: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update({"message": {"chat": {"id": chat_id}, "text": text}})

    def click(self, data: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"chat": {"id": chat_id}},
                }
            }
        )

    def test_concurrent_updates_in_same_chat_are_not_dropped(self) -> None:
        self.provider.balance_delay = 0.3
        updates = [
            {"update_id": 9_001, "message": {"chat": {"id": CHAT_ID}, "text": "/tambahsaldo"}},
            {"update_id": 9_002, "message": {"chat": {"id": CHAT_ID}, "text": "/mode"}},
        ]
        threads = [
            threading.Thread(target=self.bot.handle_update, args=(update,))
            for update in updates
        ]
        for thread in threads:
            thread.start()
            time.sleep(0.02)
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(2, len(self.sent))
        self.assertTrue(any("<b>Tambah Saldo</b>" in text for text in self.sent))
        self.assertTrue(any("<b>Mode Transaksi</b>" in text for text in self.sent))

    def test_double_tap_bank_button_creates_one_ticket(self) -> None:
        bot = self.make_bot(deposit_owner_name="Haidi")
        self.bot = bot
        self.click("/isidaldo 200000")
        before = len(self.provider.tickets)

        callback = {"data": "/bank 200000 BCA", "message": {"chat": {"id": CHAT_ID}}}
        bot.handle_update({"update_id": 9_010, "callback_query": {"id": "a", **callback}})
        bot.handle_update({"update_id": 9_011, "callback_query": {"id": "b", **callback}})

        self.assertEqual(1, len(self.provider.tickets) - before)
        tickets = self.store.find_pending_deposits()
        self.assertEqual(1, len(tickets))
        self.assertEqual("DEP-1", self.sent[-1].split("Berita transfer: <code>", 1)[1].split("</code>", 1)[0])

    def test_double_tap_confirmation_answers_once(self) -> None:
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.send("Haidi")
        self.provider.balance_value += 200_000
        self.sent.clear()

        callback = {"data": "/ceksaldo DEP-1", "message": {"chat": {"id": CHAT_ID}}}
        self.bot.handle_update({"update_id": 9_020, "callback_query": {"id": "c", **callback}})
        self.bot.handle_update({"update_id": 9_021, "callback_query": {"id": "d", **callback}})

        self.assertEqual(2, len(self.sent))
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.sent[0])
        self.assertIn("<b>Deposit Sudah Dikonfirmasi</b>", self.sent[1])
        self.assertEqual("Sukses", self.store.find_deposit("DEP-1")["status"])

    def test_new_deposit_flow_can_create_a_second_ticket(self) -> None:
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.send("Haidi")

        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.send("Haidi")

        self.assertEqual(2, len(self.provider.tickets))
        self.assertEqual(2, len(self.store.find_pending_deposits()))

if __name__ == "__main__":
    unittest.main()
