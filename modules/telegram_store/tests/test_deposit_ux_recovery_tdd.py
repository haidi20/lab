from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 998_001

class Provider(ScriptedProvider):
    def __init__(self, balance: int = 1_000_000) -> None:
        super().__init__([[product("tsel10", "Telkomsel 10.000", price=10_000)]], balance=balance)
        self._notes = 0

    def create_deposit(self, amount, bank, owner_name):
        self._notes += 1
        return {
            "rc": "00", "bank": bank, "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678", "amount": amount,
            "notes": f"DEP-UX-{self._notes}",
        }

class DepositUxRecoveryTddTests(unittest.TestCase):
    """Aturan skill telegram-bot-ux: setiap layar punya jalan keluar/lanjutan."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = Provider()
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token", service=self.service, bot_username="@hn_assistent_bot",
            send_message=lambda c, t, m=None: self.sent.append((c, t, m)),
            answer_callback_query=lambda q: None,
            update_offset_store=self.store, mode="sandbox",
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def click(self, data: str) -> None:
        self.bot.handle_update({"callback_query": {"id": f"cb-{len(self.sent)}", "data": data,
            "message": {"message_id": 1, "chat": {"id": CHAT_ID}}}})

    def last_text(self) -> str:
        return self.sent[-1][1]

    def markup(self) -> dict[str, object]:
        return self.sent[-1][2] or {}

    def buttons(self) -> list[tuple[str, str]]:
        return [
            (str(b.get("text")), str(b.get("callback_data")))
            for row in self.markup().get("inline_keyboard", [])
            for b in row
        ]

    def ticket_no(self) -> str:
        return self.last_text().split("Berita transfer: <code>", 1)[1].split("</code>", 1)[0]

    def to_ticket(self) -> str:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 Flip")
        self.send("Haidi")
        return self.ticket_no()

    def test_ticket_screen_offers_escape_to_main_menu(self) -> None:
        self.to_ticket()

        labels = dict(self.buttons())
        self.assertIn("Cek Saldo Masuk", labels)
        self.assertIn("Menu Utama", labels)
        self.assertEqual("/start", labels["Menu Utama"])

    def test_pending_balance_screen_offers_retry_and_escape(self) -> None:
        self.to_ticket()
        self.click("/ceksaldo DEP-UX-1")

        labels = dict(self.buttons())
        self.assertIn("Cek Saldo Masuk", labels)
        self.assertIn("Menu Utama", labels)

    def test_success_screen_offers_next_actions(self) -> None:
        self.to_ticket()
        self.provider.balance_value += 200_000
        self.click("/ceksaldo DEP-UX-1")

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())
        labels = dict(self.buttons())
        self.assertEqual("/produk", labels.get("Daftar Produk"))
        self.assertEqual("/tambahsaldo", labels.get("Tambah Saldo Lagi"))
        self.assertEqual("/start", labels.get("Menu Utama"))

    def test_success_screen_escape_returns_to_dashboard_with_new_balance(self) -> None:
        self.to_ticket()
        self.provider.balance_value += 200_000
        self.click("/ceksaldo DEP-UX-1")

        self.click("/start")

        self.assertIn("<b>Saldo</b>", self.last_text())
        self.assertIn("Rp 1.200.000", self.last_text())
        self.assertIn("<b>Pilih Produk</b>", self.last_text())

    def test_every_flow_callback_fits_telegram_64_byte_limit(self) -> None:
        seen: list[str] = []
        def collect():
            seen.extend(cb for _, cb in self.buttons())

        self.send("/start"); collect()
        self.click("/tambahsaldo"); collect()
        self.click("/isidaldo 200000"); collect()
        self.click("/bank 200000 Flip"); collect()
        self.send("Haidi"); collect()
        self.provider.balance_value += 200_000
        self.click("/ceksaldo DEP-UX-1"); collect()

        self.assertTrue(seen)
        for callback in seen:
            self.assertLessEqual(
                len(callback.encode("utf-8")), 64, f"callback terlalu panjang: {callback!r}"
            )

if __name__ == "__main__":
    unittest.main()
