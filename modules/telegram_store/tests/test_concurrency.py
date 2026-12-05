from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.catalog import SQLiteProductCatalog
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product


class ConcurrencyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.store = SQLiteOrderStore(self.root / "store.sqlite3")
        self.addCleanup(self.store.close)

    def service(self) -> TelegramStoreService:
        rows = [product("tsel10", "Telkomsel 10.000")]
        provider = ScriptedProvider([rows])
        catalog = SQLiteProductCatalog(self.root / "products.sqlite3")
        self.addCleanup(catalog.connection.close)
        catalog.replace_all(rows)
        return TelegramStoreService(provider, orders=self.store, catalog=catalog)

    def bot(self, service: TelegramStoreService) -> TelegramStoreBot:
        return TelegramStoreBot(
            token="token",
            service=service,
            send_message=lambda chat_id, text, reply_markup=None: None,
            answer_callback_query=lambda callback_query_id: None,
        )

    def test_simultaneous_duplicate_buy_updates_create_one_order(self) -> None:
        service = self.service()
        calls = 0

        def create(sku: str, customer_no: str, ref_id: str, testing: bool = False) -> dict[str, object]:
            nonlocal calls
            calls += 1
            time.sleep(0.05)
            return {"price": 10_000, "status": "Pending", "message": "Pesanan diterima"}

        service.digiflazz.create_transaction = create  # type: ignore[method-assign]
        bot = self.bot(service)
        first = {"update_id": 901, "message": {"chat": {"id": 71}, "text": "/beli tsel10 081234567890"}}
        second = {"update_id": 902, "message": {"chat": {"id": 71}, "text": "/beli tsel10 081234567890"}}
        threads = [threading.Thread(target=bot.handle_update, args=(update,)) for update in (first, second)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=2)

        self.assertEqual(1, calls)

    def test_simultaneous_distinct_buy_updates_create_two_orders(self) -> None:
        service = self.service()
        calls: list[str] = []

        def create(sku: str, customer_no: str, ref_id: str, testing: bool = False) -> dict[str, object]:
            calls.append(customer_no)
            return {"price": 10_000, "status": "Pending", "message": "Pesanan diterima"}

        service.digiflazz.create_transaction = create  # type: ignore[method-assign]
        bot = self.bot(service)
        first = {"update_id": 911, "message": {"chat": {"id": 72}, "text": "/beli tsel10 081234567890"}}
        second = {"update_id": 912, "message": {"chat": {"id": 72}, "text": "/beli tsel10 081234567891"}}
        threads = [threading.Thread(target=bot.handle_update, args=(update,)) for update in (first, second)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=2)

        self.assertEqual(2, len(calls))
        self.assertEqual({"081234567890", "081234567891"}, set(calls))

    def test_state_persistence_does_not_block_order_reads(self) -> None:
        service = self.service()
        bot = self.bot(service)
        errors: list[Exception] = []

        def persist() -> None:
            try:
                for index in range(50):
                    bot.set_catalog(81, [product(f"sku{index}", f"Produk {index}")])
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=persist)
        thread.start()
        for _ in range(50):
            self.store.find_all()
            bot._restore_state(81)
        thread.join(timeout=2)

        self.assertEqual([], errors)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
