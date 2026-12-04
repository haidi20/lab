from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.catalog import SQLiteProductCatalog
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product


class BuyFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def store(self) -> SQLiteOrderStore:
        store = SQLiteOrderStore(self.root / "store.sqlite3")
        self.addCleanup(store.close)
        return store

    def catalog(self, rows: list[dict[str, object]]) -> SQLiteProductCatalog:
        catalog = SQLiteProductCatalog(self.root / "products.sqlite3")
        self.addCleanup(catalog.connection.close)
        catalog.replace_all(rows)
        return catalog

    def service(self, provider: ScriptedProvider, catalog: SQLiteProductCatalog | None = None) -> TelegramStoreService:
        return TelegramStoreService(provider, orders=self.store(), catalog=catalog)

    def build_bot(self, service: TelegramStoreService) -> tuple[TelegramStoreBot, list[str]]:
        sent: list[str] = []
        bot = TelegramStoreBot(
            token="test-token",
            service=service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
        )
        return bot, sent

    def test_rejects_purchase_when_balance_is_insufficient(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]], balance=1_000)
        service = self.service(provider)
        with self.assertRaises(ValueError) as context:
            service.order("tsel10", "081234567890")
        self.assertIn("Saldo tidak cukup", str(context.exception))

    def test_unknown_sku_is_reported(self) -> None:
        provider = ScriptedProvider([[]])
        service = self.service(provider)
        with self.assertRaises(ValueError) as context:
            service.order("tidakada", "081234567890")
        self.assertIn("Produk tidak ditemukan", str(context.exception))

    def test_purchase_still_works_when_pricelist_is_rate_limited(self) -> None:
        catalog = self.catalog([product("tsel10", "Telkomsel 10.000")])
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        service = self.service(provider, catalog=catalog)
        order = service.order("tsel10", "081234567890")
        self.assertEqual("tsel10", order["sku"])
        self.assertEqual("Pending", order["status"])
        self.assertEqual(1, len(provider.created))

    def test_rate_limit_without_catalog_surfaces_provider_error(self) -> None:
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        service = self.service(provider)
        with self.assertRaises(RuntimeError) as context:
            service.order("tsel10", "081234567890")
        self.assertIn("limitasi pengecekan pricelist", str(context.exception))
        self.assertEqual([], provider.created)

    def test_inactive_product_is_rejected(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000", buyer_status=False)]])
        service = self.service(provider)
        with self.assertRaises(ValueError) as context:
            service.order("tsel10", "081234567890")
        self.assertIn("Produk tidak tersedia", str(context.exception))

    def test_invalid_phone_number_is_rejected(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        service = self.service(provider)
        with self.assertRaises(ValueError) as context:
            service.order("tsel10", "1234567890")
        self.assertIn("Format nomor HP tidak valid", str(context.exception))

    def test_repeated_order_returns_existing_invoice_without_new_transaction(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        service = self.service(provider)
        first = service.order("tsel10", "081234567890")
        second = service.order("tsel10", "081234567890")
        self.assertEqual(first["invoice"], second["invoice"])
        self.assertEqual(1, len(provider.created))

    def test_beli_command_reports_success_when_catalog_covers_rate_limit(self) -> None:
        catalog = self.catalog([product("tsel10", "Telkomsel 10.000")])
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        bot, sent = self.build_bot(self.service(provider, catalog=catalog))
        bot.handle_update({"message": {"chat": {"id": 601}, "text": "/beli tsel10 081234567890"}})
        self.assertIn("Pesanan Dibuat", sent[-1])
        self.assertNotIn("gagal", sent[-1].lower())

    def test_beli_command_reports_provider_error_without_catalog(self) -> None:
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        bot, sent = self.build_bot(self.service(provider))
        bot.handle_update({"message": {"chat": {"id": 602}, "text": "/beli tsel10 081234567890"}})
        self.assertIn("Digiflazz gagal diproses", sent[-1])
        self.assertEqual([], provider.created)


if __name__ == "__main__":
    unittest.main()
