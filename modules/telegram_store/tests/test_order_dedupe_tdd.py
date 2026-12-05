from __future__ import annotations

import time
import unittest

from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 880_001
CUSTOMER = "081234567890"

class OrderDedupeTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(self.provider)
        self.service.testing = True

    def order(self, customer: str = CUSTOMER, chat_id: int = CHAT_ID) -> dict[str, object]:
        return self.service.order("tsel10", customer, chat_id=chat_id)

    def test_sandbox_order_is_not_reused_in_production(self) -> None:
        sandbox = self.order()
        self.service.testing = False

        production = self.order()

        self.assertNotEqual(sandbox["invoice"], production["invoice"])
        self.assertEqual(2, len(self.provider.created))
        self.assertEqual([True, False], [call["testing"] for call in self.provider.created])

    def test_production_order_is_not_reused_in_sandbox(self) -> None:
        self.service.testing = False
        production = self.order()
        self.service.testing = True

        sandbox = self.order()

        self.assertNotEqual(production["invoice"], sandbox["invoice"])
        self.assertEqual(2, len(self.provider.created))

    def test_repeat_purchase_after_success_creates_new_invoice(self) -> None:
        first = self.order()
        self.service.apply_status(first["invoice"], {"status": "Sukses", "message": "ok"})

        second = self.order()

        self.assertNotEqual(first["invoice"], second["invoice"])
        self.assertEqual(2, len(self.provider.created))

    def test_failed_order_can_be_retried_with_new_invoice(self) -> None:
        first = self.order()
        self.service.apply_status(first["invoice"], {"status": "Gagal", "message": "nomor salah"})

        retry = self.order()

        self.assertNotEqual(first["invoice"], retry["invoice"])
        self.assertEqual("Pending", retry["status"])
        self.assertEqual(2, len(self.provider.created))

    def test_duplicate_order_returns_existing_invoice_even_when_balance_is_low(self) -> None:
        first = self.order()
        self.provider.balance_value = 100

        duplicate = self.order()

        self.assertEqual(first["invoice"], duplicate["invoice"])
        self.assertEqual(1, len(self.provider.created))

    def test_duplicate_order_after_dedupe_window_creates_new_invoice(self) -> None:
        first = self.order()
        stored = self.service.orders.find(first["invoice"])
        stored["created_at"] = float(stored["created_at"]) - (
            TelegramStoreService.ORDER_DEDUPE_SECONDS + 1
        )
        self.service.orders.save(stored)

        second = self.order()

        self.assertNotEqual(first["invoice"], second["invoice"])
        self.assertEqual(2, len(self.provider.created))

    def test_order_records_mode_and_creation_time(self) -> None:
        order = self.order()

        self.assertEqual("sandbox", order["mode"])
        self.assertLessEqual(abs(float(order["created_at"]) - time.time()), 5)

    def test_duplicate_is_scoped_to_chat(self) -> None:
        first = self.order()

        other_chat = self.order(chat_id=CHAT_ID + 1)

        self.assertNotEqual(first["invoice"], other_chat["invoice"])
        self.assertEqual(2, len(self.provider.created))

if __name__ == "__main__":
    unittest.main()
