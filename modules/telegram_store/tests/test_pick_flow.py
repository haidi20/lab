from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.catalog import SQLiteProductCatalog
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product


class PickFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def build(
        self,
        provider: ScriptedProvider,
        catalog: SQLiteProductCatalog | None = None,
        markup: float = 0,
    ) -> tuple[TelegramStoreBot, list[str], TelegramStoreService]:
        store = SQLiteOrderStore(self.root / "store.sqlite3")
        self.addCleanup(store.close)
        service = TelegramStoreService(provider, markup_percent=markup, orders=store, catalog=catalog)
        sent: list[str] = []
        bot = TelegramStoreBot(
            token="test-token",
            service=service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
        )
        return bot, sent, service

    def catalog(self, rows: list[dict[str, object]]) -> SQLiteProductCatalog:
        catalog = SQLiteProductCatalog(self.root / "products.sqlite3")
        self.addCleanup(catalog.connection.close)
        catalog.replace_all(rows)
        return catalog

    def test_pick_works_from_catalog_when_pricelist_is_rate_limited(self) -> None:
        catalog = self.catalog([product("tsel10", "Telkomsel 10.000")])
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        bot, sent, _ = self.build(provider, catalog=catalog, markup=10)
        bot.handle_update({"message": {"chat": {"id": 701}, "text": "/pilih tsel10"}})
        self.assertIn("Produk dipilih: <b>Telkomsel 10K</b>", sent[-1])
        self.assertIn("Rp 12.210", sent[-1])

    def test_pick_without_argument_is_rejected_gracefully(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        bot, sent, _ = self.build(provider)
        bot.handle_update({"message": {"chat": {"id": 702}, "text": "/pilih"}})
        self.assertIn("Format: /pilih", sent[-1])

    def test_pick_unknown_sku_reports_not_found(self) -> None:
        provider = ScriptedProvider([[]])
        bot, sent, _ = self.build(provider)
        bot.handle_update({"message": {"chat": {"id": 703}, "text": "/pilih tsel99"}})
        self.assertIn("Produk tidak ditemukan", sent[-1])

    def test_pick_reports_provider_error_without_catalog(self) -> None:
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        bot, sent, _ = self.build(provider)
        bot.handle_update({"message": {"chat": {"id": 704}, "text": "/pilih tsel10"}})
        self.assertIn("Daftar produk gagal dimuat", sent[-1])
        self.assertIn("limitasi pengecekan pricelist", sent[-1])

    def test_pick_then_customer_number_creates_order_from_catalog(self) -> None:
        catalog = self.catalog([product("tsel10", "Telkomsel 10.000")])
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        bot, sent, _ = self.build(provider, catalog=catalog)
        bot.handle_update({"message": {"chat": {"id": 705}, "text": "/pilih tsel10"}})
        bot.handle_update({"message": {"chat": {"id": 705}, "text": "081234567890"}})
        bot.handle_update(
            {
                "callback_query": {
                    "id": "cb-pay",
                    "data": "v1:pay",
                    "message": {"chat": {"id": 705}},
                }
            }
        )
        self.assertIn("Pesanan Dibuat", sent[-1])
        self.assertEqual("tsel10", provider.created[0]["sku"])
        self.assertEqual("081234567890", provider.created[0]["customer_no"])

    def test_pick_from_inline_callback_selects_product(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        bot, sent, _ = self.build(provider)
        bot.handle_update(
            {"callback_query": {"id": "cb-pick", "data": "/pilih tsel10", "message": {"chat": {"id": 706}}}}
        )
        self.assertIn("Produk dipilih", sent[-1])


if __name__ == "__main__":
    unittest.main()
