from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 71


class RestartStepsTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.deposits: list[tuple[int, str, str]] = []

        def create_deposit(
            amount: int, bank: str, owner_name: str
        ) -> dict[str, object]:
            self.deposits.append((amount, bank, owner_name))
            return {
                "rc": "00",
                "amount": amount,
                "bank": bank,
                "payment_method": "Virtual Account",
                "account_no": "8808",
                "notes": f"DEP-{len(self.deposits)}",
            }

        self.service.digiflazz.create_deposit = create_deposit  # type: ignore[method-assign]

    def make_bot(self) -> tuple[TelegramStoreBot, list[tuple[int, str]]]:
        sent: list[tuple[int, str]] = []
        bot = TelegramStoreBot(
            token="token",
            service=self.service,
            send_message=lambda chat_id, text, reply_markup=None: sent.append(
                (chat_id, text)
            ),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
        )
        return bot, sent

    def test_deposit_bank_choice_survives_restart(self) -> None:
        bot, _ = self.make_bot()
        bot.handle_update(
            {"message": {"chat": {"id": CHAT_ID}, "text": "/isidaldo 200000 BCA"}}
        )

        restarted, sent = self.make_bot()
        restarted.handle_update(
            {"message": {"chat": {"id": CHAT_ID}, "text": "Haidi"}}
        )

        self.assertIn("Tiket Deposit Dibuat", sent[-1][1])
        self.assertEqual([(200000, "BCA", "Haidi")], self.deposits)

    def test_deposit_confirmation_button_survives_restart(self) -> None:
        bot, _ = self.make_bot()
        bot.handle_update(
            {"message": {"chat": {"id": CHAT_ID}, "text": "/isidaldo 200000 BCA Haidi"}}
        )
        ticket_no = self.store.find_pending_deposits()[0]["notes"]
        self.provider.balance_value += 200_000

        restarted, sent = self.make_bot()
        restarted.handle_update(
            {
                "callback_query": {
                    "id": "cb-after-restart",
                    "data": f"/ceksaldo {ticket_no}",
                    "message": {"chat": {"id": CHAT_ID}},
                }
            }
        )

        self.assertIn("Saldo Berhasil Ditambahkan", sent[-1][1])
        self.assertEqual("Sukses", self.store.find_deposit(ticket_no)["status"])

    def test_purchase_customer_step_survives_restart(self) -> None:
        bot, _ = self.make_bot()
        bot.handle_update(
            {"message": {"chat": {"id": CHAT_ID}, "text": "/pilih tsel10"}}
        )

        restarted, sent = self.make_bot()
        restarted.handle_update(
            {"message": {"chat": {"id": CHAT_ID}, "text": "081234567890"}}
        )
        restarted.handle_update(
            {
                "callback_query": {
                    "id": "cb-pay",
                    "data": "v1:pay",
                    "message": {"chat": {"id": CHAT_ID}},
                }
            }
        )

        self.assertIn("Pesanan Dibuat", sent[-1][1])
        self.assertEqual(1, len(self.provider.created))


if __name__ == "__main__":
    unittest.main()
