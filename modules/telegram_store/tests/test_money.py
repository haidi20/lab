from __future__ import annotations

import unittest

from modules.telegram_store.service import InMemoryOrderStore, TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product, sign_for

USERNAME = "store-user"
API_KEY = "store-key"


class MoneyTests(unittest.TestCase):
    def service(self, price: int = 10_000, markup: float = 10) -> tuple[TelegramStoreService, InMemoryOrderStore]:
        rows = [product("tsel10", "Telkomsel 10.000", price=price)]
        provider = ScriptedProvider([rows], balance=1_000_000, prices={"tsel10": price})
        orders = InMemoryOrderStore()
        service = TelegramStoreService(
            provider,
            markup_percent=markup,
            orders=orders,
            digiflazz_username=USERNAME,
            digiflazz_api_key=API_KEY,
        )
        return service, orders

    def webhook(self, service: TelegramStoreService, invoice: str, status: str) -> bool:
        payload = {"ref_id": invoice, "status": status, "message": status}
        return service.apply_webhook(payload, signature=sign_for(USERNAME, API_KEY, invoice))

    def test_sale_price_applies_ppn_before_markup(self) -> None:
        expected = 10_000 * 1.11 * 1.10
        self.assertEqual(int(expected), TelegramStoreService.sale_price(10_000, 10))
        self.assertEqual(0, TelegramStoreService.sale_price(0, 100))

    def test_sale_price_never_drops_below_cost_with_negative_markup(self) -> None:
        for price in (10_000, -10_000, 0):
            with self.subTest(price=price):
                actual = TelegramStoreService.sale_price(price, -100)
                self.assertGreaterEqual(actual, 0)
                self.assertGreaterEqual(actual, price)

    def test_rupiah_format_is_readable_for_both_currencies(self) -> None:
        self.assertEqual("Rp 1.250.000", TelegramStoreService.format_rupiah(1_250_000))
        self.assertEqual("Rp 0", TelegramStoreService.format_rupiah(0))

    def test_success_and_failure_ledgers_are_opposites(self) -> None:
        for status, event_type, negative in (("Sukses", "purchase", True), ("Gagal", "reversal", False)):
            with self.subTest(status=status):
                service, orders = self.service()
                order = service.order("tsel10", "081234567890")
                self.assertTrue(self.webhook(service, str(order["invoice"]), status))
                entries = orders.ledger_entries(str(order["invoice"]))
                self.assertEqual(1, len(entries))
                self.assertEqual(event_type, entries[0]["event_type"])
                self.assertEqual(negative, int(entries[0]["amount"]) < 0)
                self.assertEqual(int(order["sale_price"]), abs(int(entries[0]["amount"])))

    def test_final_status_ledger_is_recorded_exactly_once(self) -> None:
        service, orders = self.service()
        order = service.order("tsel10", "081234567890")
        invoice = str(order["invoice"])
        self.assertTrue(self.webhook(service, invoice, "Sukses"))
        self.assertFalse(self.webhook(service, invoice, "Sukses"))
        self.assertEqual(1, len(orders.ledger_entries(invoice)))

    def test_insufficient_balance_blocks_order_before_provider(self) -> None:
        service, _ = self.service(price=1_000_000)
        service.digiflazz.balance_value = 1
        with self.assertRaisesRegex(ValueError, "Saldo tidak cukup"):
            service.order("tsel10", "081234567890")
        self.assertEqual([], service.digiflazz.created)


if __name__ == "__main__":
    unittest.main()
