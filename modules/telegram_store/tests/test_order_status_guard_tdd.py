from __future__ import annotations

import unittest

from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 881_001
CUSTOMER = "081234567890"

class OrderStatusGuardTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(self.provider)
        self.order = self.service.order("tsel10", CUSTOMER, chat_id=CHAT_ID)
        self.invoice = str(self.order["invoice"])

    def test_late_pending_webhook_does_not_downgrade_success(self) -> None:
        self.service.apply_webhook(
            {"ref_id": self.invoice, "status": "Sukses", "message": "ok"},
            trust_unauthenticated=True,
        )

        changed = self.service.apply_webhook(
            {"ref_id": self.invoice, "status": "Pending", "message": "telat"},
            trust_unauthenticated=True,
        )

        self.assertFalse(changed)
        stored = self.service.orders.find(self.invoice)
        self.assertEqual("Sukses", stored["status"])
        self.assertEqual("ok", stored["message"])

    def test_late_pending_status_check_does_not_downgrade_success(self) -> None:
        self.service.apply_status(self.invoice, {"status": "Sukses", "message": "ok"})
        self.provider.status_response = {"status": "Pending", "message": "telat"}

        refreshed = self.service.status(self.invoice)

        self.assertEqual("Sukses", refreshed["status"])
        self.assertEqual("ok", refreshed["message"])

    def test_failed_order_can_still_become_success(self) -> None:
        self.service.apply_status(self.invoice, {"status": "Gagal", "message": "gangguan"})
        self.provider.status_response = {"status": "Sukses", "message": "dikoreksi"}

        refreshed = self.service.status(self.invoice)

        self.assertEqual("Sukses", refreshed["status"])
        self.assertEqual("dikoreksi", refreshed["message"])

    def test_success_ledger_stays_single_after_repeated_success(self) -> None:
        for message in ("pertama", "kedua", "ketiga"):
            self.service.apply_webhook(
                {"ref_id": self.invoice, "status": "Sukses", "message": message},
                trust_unauthenticated=True,
            )

        entries = self.service.orders.ledger_entries(self.invoice)

        self.assertEqual(1, len(entries))
        self.assertEqual("purchase", entries[0]["event_type"])

    def test_pending_order_still_accepts_success(self) -> None:
        refreshed = self.service.apply_status(
            self.invoice, {"status": "Sukses", "message": "lunas"}
        )

        self.assertEqual("Sukses", refreshed["status"])

    def test_success_can_still_be_refunded_to_failed(self) -> None:
        self.service.apply_status(self.invoice, {"status": "Sukses", "message": "ok"})

        changed = self.service.apply_webhook(
            {"ref_id": self.invoice, "status": "Gagal", "message": "refund"},
            trust_unauthenticated=True,
        )

        self.assertTrue(changed)
        stored = self.service.orders.find(self.invoice)
        self.assertEqual("Gagal", stored["status"])
        self.assertEqual("refund", stored["message"])

if __name__ == "__main__":
    unittest.main()
