from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.catalog import SQLiteProductCatalog
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 940_001
OTHER_CHAT_ID = 940_002
CUSTOMER_NO = "081234554320"


class PurchaseFlowTddTests(unittest.TestCase):
    """End to end purchase scenarios driven from the menu buttons."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.store = SQLiteOrderStore(self.root / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(
            self.provider, orders=self.store, markup_percent=10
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

    def send(self, text: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update({"message": {"chat": {"id": chat_id}, "text": text}})

    def last_text(self) -> str:
        return self.sent[-1][1]

    def callbacks(self) -> list[str]:
        markup = self.sent[-1][2] or {}
        return [
            str(button["callback_data"])
            for row in markup.get("inline_keyboard", [])
            for button in row
        ]

    def purchase(self, chat_id: int = CHAT_ID) -> str:
        self.click("/produk", chat_id=chat_id)
        self.click("1", chat_id=chat_id)
        self.send(CUSTOMER_NO, chat_id=chat_id)
        self.click("v1:pay", chat_id=chat_id)
        return self.last_text().split("Invoice: <code>", 1)[1].split("</code>", 1)[0]

    def test_menu_to_successful_purchase(self) -> None:
        self.click("/start")
        self.assertIn("Selamat datang", self.last_text())

        self.click("/produk")
        self.assertIn("<b>Daftar Produk</b>", self.last_text())
        self.assertIn("Telkomsel 10K", self.last_text())

        self.click("1")
        self.assertIn("Produk dipilih", self.last_text())
        self.assertIn("Rp 12.210", self.last_text())

        self.send(CUSTOMER_NO)
        self.assertIn("<b>Konfirmasi pesanan</b>", self.last_text())
        self.click("v1:pay")
        text = self.last_text()
        self.assertIn("<b>Pesanan Dibuat</b>", text)
        self.assertIn("Telkomsel 10K", text)
        self.assertIn("Status: <b>Pending</b>", text)

        invoice = text.split("Invoice: <code>", 1)[1].split("</code>", 1)[0]
        self.assertEqual(1, len(self.provider.created))
        self.assertEqual(CUSTOMER_NO, self.provider.created[0]["customer_no"])
        self.assertEqual(CHAT_ID, self.store.find(invoice)["chat_id"])

    def test_purchase_with_invalid_customer_number_keeps_product_selected(self) -> None:
        self.click("/produk")
        self.click("1")

        self.send("12345")

        self.assertIn("Pesanan gagal", self.last_text())
        self.assertIn("Format nomor HP tidak valid", self.last_text())
        self.assertEqual([], self.provider.created)

        self.send(CUSTOMER_NO)
        self.assertIn("<b>Konfirmasi pesanan</b>", self.last_text())
        self.click("v1:pay")
        self.assertIn("<b>Pesanan Dibuat</b>", self.last_text())
        self.assertEqual(1, len(self.provider.created))

    def test_purchase_with_insufficient_balance_is_reported(self) -> None:
        self.provider.balance_value = 1_000
        self.click("/produk")
        self.click("1")

        self.send(CUSTOMER_NO)
        self.click("v1:pay")

        self.assertIn("Saldo tidak cukup", self.last_text())
        self.assertEqual([], self.provider.created)

    def test_purchase_with_zero_balance_points_to_tambah_saldo_menu(self) -> None:
        self.provider.balance_value = 0
        self.click("/produk")
        self.click("1")

        self.send(CUSTOMER_NO)
        self.click("v1:pay")

        self.assertIn("menu Tambah Saldo", self.last_text())
        self.assertEqual([], self.provider.created)

    def test_purchase_when_provider_rejects_creation_is_reported(self) -> None:
        def failing_create(*args, **kwargs):
            raise RuntimeError("provider sedang gangguan")

        self.provider.create_transaction = failing_create  # type: ignore[method-assign]
        self.click("/produk")
        self.click("1")

        self.send(CUSTOMER_NO)
        self.click("v1:pay")

        self.assertIn("provider sedang gangguan", self.last_text())
        self.assertIn("Pesanan gagal", self.last_text())

    def test_status_after_purchase_reports_provider_status(self) -> None:
        invoice = self.purchase()
        self.provider.status_response = {"status": "Sukses", "message": "Transaksi berhasil"}

        self.click("/cekstatus")

        text = self.last_text()
        self.assertIn("<b>Status Transaksi</b>", text)
        self.assertIn(invoice, text)
        self.assertIn("Status: <b>Sukses</b>", text)
        self.assertIn(f"/status {invoice}", self.callbacks())
        self.assertEqual("Sukses", self.store.find(invoice)["status"])

    def test_status_refresh_button_rechecks_provider(self) -> None:
        invoice = self.purchase()
        self.provider.status_response = {"status": "Gagal", "message": "Nomor tidak valid"}

        self.click(f"/status {invoice}")

        self.assertIn("Status: <b>Gagal</b>", self.last_text())
        self.assertIn("Nomor tidak valid", self.last_text())
        self.assertEqual("Gagal", self.store.find(invoice)["status"])

    def test_status_survives_bot_restart(self) -> None:
        invoice = self.purchase()
        self.provider.status_response = {"status": "Sukses", "message": "Transaksi berhasil"}
        self.bot = self.make_bot()

        self.click("/cekstatus")

        self.assertIn(invoice, self.last_text())
        self.assertIn("Status: <b>Sukses</b>", self.last_text())

    def test_purchase_is_idempotent_for_same_customer(self) -> None:
        first = self.purchase()
        self.click("/produk")
        self.click("1")
        self.send(CUSTOMER_NO)
        self.click("v1:pay")

        second = self.last_text().split("Invoice: <code>", 1)[1].split("</code>", 1)[0]
        self.assertEqual(first, second)
        self.assertEqual(1, len(self.provider.created))

    def test_purchase_from_other_chat_has_its_own_invoice(self) -> None:
        first = self.purchase(CHAT_ID)
        second = self.purchase(OTHER_CHAT_ID)

        self.assertNotEqual(first, second)
        self.assertEqual(CHAT_ID, self.store.find(first)["chat_id"])
        self.assertEqual(OTHER_CHAT_ID, self.store.find(second)["chat_id"])

    def test_status_from_other_chat_cannot_read_invoice(self) -> None:
        invoice = self.purchase(CHAT_ID)
        self.provider.status_response = {"status": "Sukses", "message": "Transaksi berhasil"}

        self.click(f"/status {invoice}", chat_id=OTHER_CHAT_ID)

        self.assertIn("Invoice tidak ditemukan", self.last_text())
        self.assertNotIn("Status: <b>Sukses</b>", self.last_text())

    def test_status_without_history_lists_no_transaction(self) -> None:
        self.click("/cekstatus")

        text = self.last_text()
        self.assertIn("Belum ada transaksi", text)
        self.assertIn("Saldo: <code>Rp 1.000.000</code>", text)

    def test_status_with_unknown_invoice_is_reported(self) -> None:
        self.click("/status HN-TIDAKADA")

        text = self.last_text()
        self.assertIn("<b>Invoice tidak ditemukan</b>", text)
        self.assertIn("HN-TIDAKADA", text)

    def test_status_when_provider_status_fails_keeps_local_order(self) -> None:
        invoice = self.purchase()
        self.provider.status_response = RuntimeError("status provider down")

        self.click(f"/status {invoice}")

        self.assertIn("Status: <b>Pending</b>", self.last_text())
        self.assertEqual("Pending", self.store.find(invoice)["status"])

    def test_product_list_when_provider_fails_is_reported(self) -> None:
        self.provider.results = [RuntimeError("pricelist down")]

        self.click("/produk")

        self.assertIn("Daftar produk gagal dimuat", self.last_text())
        self.assertIn("pricelist down", self.last_text())

    def test_product_number_out_of_range_is_reported(self) -> None:
        self.click("/produk")

        self.click("9")

        self.assertIn("Nomor produk tidak ada di daftar", self.last_text())

    def test_hide_and_show_product_keypad(self) -> None:
        self.click("/produk")

        self.click("/sembunyikan")
        texts = "\n".join(text for _, text, _ in self.sent)
        self.assertIn("disembunyikan", texts)

        self.click("/angka")
        self.assertIn("Pilih nomor produk", self.last_text())

    def test_unknown_command_is_reported(self) -> None:
        self.send("/tidakada")

        self.assertIn("Perintah tidak dikenal", self.last_text())

    def test_legacy_beli_command_still_creates_order(self) -> None:
        self.send(f"/beli tsel10 {CUSTOMER_NO}")

        text = self.last_text()
        self.assertIn("<b>Pesanan Dibuat</b>", text)
        self.assertEqual(1, len(self.provider.created))
        invoice = text.split("Invoice: <code>", 1)[1].split("</code>", 1)[0]
        self.assertEqual(CHAT_ID, self.store.find(invoice)["chat_id"])

    def test_legacy_beli_command_requires_two_arguments(self) -> None:
        self.send("/beli tsel10")

        self.assertIn("Format: /beli", self.last_text())
        self.assertEqual([], self.provider.created)

    def test_legacy_beli_rejects_invalid_customer_number(self) -> None:
        self.send("/beli tsel10 12345")

        text = self.last_text()
        self.assertIn("Format nomor HP tidak valid", text)
        self.assertEqual([], self.provider.created)

    def test_same_customer_from_two_chats_gets_separate_orders(self) -> None:
        first = self.purchase(CHAT_ID)
        second = self.purchase(OTHER_CHAT_ID)

        self.assertNotEqual(first, second)
        self.assertEqual(2, len(self.provider.created))
        self.assertEqual(2, len(self.store.find_all()))

    def test_status_can_only_refresh_own_invoice(self) -> None:
        invoice = self.purchase(CHAT_ID)
        self.provider.status_response = {"status": "Sukses", "message": "Transaksi berhasil"}

        self.click(f"/status {invoice}", chat_id=OTHER_CHAT_ID)
        self.assertIn("Invoice tidak ditemukan", self.last_text())
        self.assertEqual(0, self.provider.status_calls)

    def test_webhook_updates_order_created_from_menu(self) -> None:
        invoice = self.purchase()

        applied = self.service.apply_webhook(
            {"ref_id": invoice, "status": "Sukses", "message": "Transaksi berhasil"},
            trust_unauthenticated=True,
        )

        self.assertTrue(applied)
        order = self.store.find(invoice)
        self.assertEqual("Sukses", order["status"])
        self.assertEqual(CHAT_ID, order["chat_id"])
        self.assertEqual(
            [{"invoice": invoice, "event_type": "purchase", "amount": -12_210}],
            self.store.ledger_entries(invoice),
        )

    def test_duplicate_webhook_is_ignored(self) -> None:
        invoice = self.purchase()
        payload = {"ref_id": invoice, "status": "Sukses", "message": "Transaksi berhasil"}

        self.assertTrue(self.service.apply_webhook(payload, trust_unauthenticated=True))
        self.assertFalse(self.service.apply_webhook(payload, trust_unauthenticated=True))
        self.assertEqual(1, len(self.store.webhook_events()))

    def test_duplicate_update_is_processed_once(self) -> None:
        update = {
            "update_id": 55_001,
            "message": {"chat": {"id": CHAT_ID}, "text": "/produk"},
        }

        self.bot.handle_update(update)
        messages_after_first = len(self.sent)
        self.bot.handle_update(update)

        self.assertEqual(messages_after_first, len(self.sent))

    def test_two_chats_do_not_share_catalog_numbers(self) -> None:
        self.click("/produk", chat_id=CHAT_ID)

        self.click("1", chat_id=OTHER_CHAT_ID)

        text = self.last_text()
        self.assertNotIn("Produk dipilih", text)
        self.assertEqual([], self.provider.created)


if __name__ == "__main__":
    unittest.main()
