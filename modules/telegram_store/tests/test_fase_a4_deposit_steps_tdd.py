from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import (
    DEPOSIT_STEP_TOTAL,
    TelegramStoreBot,
    deposit_progress,
    format_deposit_menu,
    format_deposit_ticket,
)
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 979_001

class DepositStepProvider(ScriptedProvider):
    def __init__(self) -> None:
        super().__init__([[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000)

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount,
            "notes": "DEP-STEP-1",
        }

class DepositStepProgressTddTests(unittest.TestCase):
    """Tambah Saldo menampilkan posisi langkah supaya user tahu sisa proses."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = DepositStepProvider()
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            send_message=lambda chat_id, text, markup=None: self.sent.append(
                (chat_id, text, markup)
            ),
            answer_callback_query=lambda query_id: None,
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
                    "message": {"message_id": 12, "chat": {"id": CHAT_ID}},
                }
            }
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def test_progress_helper_uses_four_steps(self) -> None:
        self.assertEqual(4, DEPOSIT_STEP_TOTAL)
        self.assertEqual("Langkah 2 dari 4 · Pilih nominal", deposit_progress(2, "Pilih nominal"))

    def test_nominal_screen_shows_step_two(self) -> None:
        self.send("/tambahsaldo")

        self.assertIn("(2/4)", self.last_text())
        self.assertIn("<b>Tambah Saldo</b> (2/4)", self.last_text())

    def test_bank_screen_shows_step_three(self) -> None:
        self.send("/tambahsaldo")
        self.click("/isidaldo 200000")

        self.assertIn("Langkah 3 dari 4", self.last_text())
        self.assertIn("<b>Pilih Bank</b>", self.last_text())
        self.assertIn("Deposit: <b>Rp 200.000</b>", self.last_text())

    def test_owner_name_prompt_shows_step_four(self) -> None:
        self.send("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")

        self.assertIn("Langkah 4 dari 4", self.last_text())

    def test_ticket_shows_step_four_of_four(self) -> None:
        self.send("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.send("Haidi")

        text = self.last_text()
        self.assertIn("Langkah 4 dari 4", text)
        self.assertIn("<b>Tiket Deposit Dibuat</b>", text)

    def test_menu_formatter_keeps_step_line_after_title(self) -> None:
        text = format_deposit_menu(1_000_000)
        lines = text.splitlines()

        self.assertIn("<b>Tambah Saldo</b> (2/4)", lines[0])
        self.assertIn("(2/4)", lines[0])

    def test_ticket_formatter_keeps_step_line_after_title(self) -> None:
        text = format_deposit_ticket(
            {
                "bank": "BCA",
                "payment_method": "Virtual Account",
                "account_no": "8808 1234 5678",
                "amount": 200_000,
                "notes": "DEP-1",
            },
            200_000,
        )
        lines = text.splitlines()

        self.assertEqual("<b>Tiket Deposit Dibuat</b>", lines[0])
        self.assertIn("Langkah 4 dari 4", lines[1])

if __name__ == "__main__":
    unittest.main()
