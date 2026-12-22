from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot, order_status_keyboard, order_status_stage
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 978_001
CUSTOMER_NO = "081234554320"

class OrderStatusScreenTddTests(unittest.TestCase):
    """Layar status pesanan punya tahap jelas dan selalu ada tombol keluar."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, markup=None: self.sent.append(
                (chat_id, text, markup)
            ),
            answer_callback_query=lambda query_id: None,
            update_offset_store=self.store,
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def last_text(self) -> str:
        return self.sent[-1][1]

    def buttons(self) -> list[dict[str, str]]:
        markup = self.sent[-1][2] or {}
        return [
            button
            for row in markup.get("inline_keyboard", [])
            for button in row
        ]

    def callbacks(self) -> list[str]:
        return [str(button.get("callback_data")) for button in self.buttons()]

    def place_order(self) -> str:
        self.send(f"/beli tsel10 {CUSTOMER_NO}")
        return self.last_text().split("Invoice: <code>", 1)[1].split("</code>", 1)[0]

    def test_stage_labels_cover_all_order_states(self) -> None:
        self.assertEqual("\u23f3 Pesanan diterima", order_status_stage("Pending"))
        self.assertEqual("\u23f3 Sedang diproses", order_status_stage("Diproses"))
        self.assertEqual("\u2705 Berhasil", order_status_stage("Sukses"))
        self.assertEqual("\u274c Gagal", order_status_stage("Gagal"))

    def test_pending_status_screen_has_refresh_and_menu(self) -> None:
        invoice = self.place_order()
        self.provider.status_response = {"status": "Pending", "message": "menunggu"}

        self.send(f"/status {invoice}")

        text = self.last_text()
        self.assertIn("Status Transaksi", text)
        self.assertIn("\u23f3", text)
        self.assertIn(f"/status {invoice}", self.callbacks())
        self.assertIn("/start", self.callbacks())

    def test_success_screen_offers_buy_again(self) -> None:
        invoice = self.place_order()
        self.provider.status_response = {"status": "Sukses", "message": "ok"}

        self.send(f"/status {invoice}")

        self.assertIn("\u2705 Berhasil", self.last_text())
        self.assertIn("/produk", self.callbacks())
        self.assertIn("/start", self.callbacks())

    def test_failed_screen_offers_retry_help_and_menu(self) -> None:
        invoice = self.place_order()
        self.provider.status_response = {"status": "Gagal", "message": "nomor salah"}

        self.send(f"/status {invoice}")

        self.assertIn("\u274c Gagal: nomor salah", self.last_text())
        self.assertIn("v1:help", self.callbacks())
        self.assertIn("/start", self.callbacks())

    def test_keyboard_always_has_more_than_one_row(self) -> None:
        for status in ("Pending", "Diproses", "Sukses", "Gagal"):
            rows = order_status_keyboard("HN-1", status)["inline_keyboard"]
            self.assertGreaterEqual(len(rows), 2, status)

    def test_help_callback_explains_how_to_reach_admin(self) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": "cb-help",
                    "data": "v1:help",
                    "message": {"message_id": 5, "chat": {"id": CHAT_ID}},
                }
            }
        )

        self.assertIn("admin", self.last_text().lower())
        self.assertIn("/start", self.callbacks())

if __name__ == "__main__":
    unittest.main()
