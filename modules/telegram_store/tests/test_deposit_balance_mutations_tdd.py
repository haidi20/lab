from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 883_001
CUSTOMER = "081234567890"

class DepositProvider(ScriptedProvider):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.tickets = 0

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.tickets += 1
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount,
            "notes": f"DEP-{self.tickets}",
        }

class DepositBalanceMutationTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = DepositProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[str] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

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

    def create_ticket(self) -> str:
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.send("Haidi")
        return self.sent[-1].split("Berita transfer: <code>", 1)[1].split("</code>", 1)[0]

    def test_refund_after_failed_purchase_does_not_confirm_deposit(self) -> None:
        self.provider.balance_value = 711_400
        order = self.service.order("tsel10", CUSTOMER, chat_id=CHAT_ID)
        self.provider.balance_value = 711_400
        ticket_no = self.create_ticket()
        self.assertEqual(711_400, self.store.find_deposit(ticket_no)["balance_before"])
        self.service.apply_webhook(
            {"ref_id": order["invoice"], "status": "Gagal", "message": "gagal"},
            trust_unauthenticated=True,
        )
        # Refund only restores the 11.100 that was spent, not the 200.000 deposit.
        self.provider.balance_value = 722_500

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("<b>Saldo Belum Masuk</b>", self.sent[-1])
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])

    def test_purchase_after_deposit_still_confirms_deposit(self) -> None:
        ticket_no = self.create_ticket()
        self.provider.balance_value = 1_200_000
        order = self.service.order("tsel10", CUSTOMER, chat_id=CHAT_ID)
        self.provider.balance_value = 1_189_900
        self.service.apply_webhook(
            {"ref_id": order["invoice"], "status": "Sukses", "message": "ok"},
            trust_unauthenticated=True,
        )

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.sent[-1])
        self.assertEqual("Sukses", self.store.find_deposit(ticket_no)["status"])

    def test_expired_deposit_ticket_is_reported(self) -> None:
        ticket_no = self.create_ticket()
        ticket = self.store.find_deposit(ticket_no)
        ticket["created_at"] = ticket["created_at"] - (
            TelegramStoreBot.DEPOSIT_TTL_SECONDS + 60
        )
        self.store.save_deposit(ticket)
        self.provider.balance_value = 1_200_000

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("<b>Tiket deposit kedaluwarsa</b>", self.sent[-1])
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])

    def test_known_mutation_keeps_second_ticket_pending(self) -> None:
        first = self.create_ticket()
        second = self.create_ticket()
        self.provider.balance_value += 200_000

        self.click(f"/ceksaldo {first}")

        self.assertEqual("Sukses", self.store.find_deposit(first)["status"])
        self.assertEqual("Pending", self.store.find_deposit(second)["status"])
        self.click(f"/ceksaldo {second}")
        self.assertIn("<b>Saldo Belum Masuk</b>", self.sent[-1])

if __name__ == "__main__":
    unittest.main()
