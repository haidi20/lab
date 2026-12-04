from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product, sign_for

USERNAME = "store-user"
API_KEY = "store-key"


class OrderLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        self.service = TelegramStoreService(
            self.provider,
            orders=self.store,
            digiflazz_username=USERNAME,
            digiflazz_api_key=API_KEY,
        )

    def webhook(self, invoice: str, status: str, message: str = "") -> bool:
        payload = {"ref_id": invoice, "status": status, "message": message}
        return self.service.apply_webhook(payload, signature=sign_for(USERNAME, API_KEY, invoice))

    def test_order_starts_pending_with_invoice_and_store_record(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.assertTrue(str(order["invoice"]).startswith("HN-"))
        self.assertEqual("Pending", order["status"])
        self.assertEqual("Pending", self.store.find(order["invoice"])["status"])
        self.assertEqual([], self.store.ledger_entries(order["invoice"]))

    def test_success_webhook_records_single_purchase_ledger(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.assertTrue(self.webhook(order["invoice"], "Sukses", "Transaksi berhasil"))
        entries = self.store.ledger_entries(order["invoice"])
        self.assertEqual(1, len(entries))
        self.assertEqual("purchase", entries[0]["event_type"])
        self.assertEqual(-int(order["sale_price"]), entries[0]["amount"])
        self.assertEqual("Sukses", self.store.find(order["invoice"])["status"])

    def test_failure_webhook_records_reversal_ledger(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.assertTrue(self.webhook(order["invoice"], "Gagal", "Saldo habis"))
        entries = self.store.ledger_entries(order["invoice"])
        self.assertEqual(1, len(entries))
        self.assertEqual("reversal", entries[0]["event_type"])
        self.assertEqual("Gagal", self.store.find(order["invoice"])["status"])

    def test_duplicate_webhook_does_not_double_ledger(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.assertTrue(self.webhook(order["invoice"], "Sukses", "Transaksi berhasil"))
        self.assertFalse(self.webhook(order["invoice"], "Sukses", "Transaksi berhasil"))
        self.assertEqual(1, len(self.store.ledger_entries(order["invoice"])))

    def test_webhook_without_status_keeps_previous_status(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.webhook(order["invoice"], "", "")
        self.assertEqual("Pending", self.store.find(order["invoice"])["status"])

    def test_unknown_invoice_is_ignored(self) -> None:
        self.assertFalse(self.webhook("HN-UNKNOWN", "Sukses"))
        self.assertEqual([], self.store.find_all())

    def test_status_falls_back_to_store_when_provider_fails(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.provider.status_response = RuntimeError("Digiflazz tidak merespons")
        status = self.service.status(order["invoice"])
        self.assertEqual("Pending", status["status"])
        self.assertEqual(order["invoice"], status["invoice"])


if __name__ == "__main__":
    unittest.main()
