from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.catalog import SQLiteProductCatalog
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product


class SessionStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.store = SQLiteOrderStore(self.root / "store.sqlite3")
        self.addCleanup(self.store.close)

    def service(self, rows: list[dict[str, object]]) -> TelegramStoreService:
        provider = ScriptedProvider([rows])
        catalog = SQLiteProductCatalog(self.root / "products.sqlite3")
        self.addCleanup(catalog.connection.close)
        catalog.replace_all(rows)
        return TelegramStoreService(provider, orders=self.store, catalog=catalog)

    def bot(self, service: TelegramStoreService) -> tuple[TelegramStoreBot, list[str]]:
        sent: list[str] = []
        bot = TelegramStoreBot(
            token="token",
            service=service,
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
        )
        return bot, sent

    def pay(self, bot: TelegramStoreBot, chat_id: int) -> None:
        bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-pay-{chat_id}",
                    "data": "v1:pay",
                    "message": {"chat": {"id": chat_id}},
                }
            }
        )

    def test_selection_survives_bot_restart(self) -> None:
        service = self.service([product("tsel10", "Telkomsel 10.000")])
        first, _ = self.bot(service)
        first.handle_update({"message": {"chat": {"id": 41}, "text": "/pilih tsel10"}})

        restarted, sent = self.bot(service)
        restarted.handle_update({"message": {"chat": {"id": 41}, "text": "081234567890"}})
        self.pay(restarted, 41)

        self.assertIn("Pesanan Dibuat", sent[-1])
        self.assertEqual(1, len(service.digiflazz.created))

    def test_deferred_deposit_bank_survives_bot_restart(self) -> None:
        service = self.service([product("tsel10", "Telkomsel 10.000")])
        first, _ = self.bot(service)
        deposits: list[tuple[int, str, str]] = []
        service.digiflazz.create_deposit = (  # type: ignore[method-assign]
            lambda amount, bank, owner_name: deposits.append((amount, bank, owner_name))
            or {"rc": "00", "amount": amount, "bank": bank, "payment_method": "Virtual Account", "account_no": "1", "notes": "DEP-1"}
        )
        first.deposit_owner_name = ""
        first.handle_update({"message": {"chat": {"id": 42}, "text": "/isidaldo 200000 BCA"}})

        restarted, sent = self.bot(service)
        restarted.deposit_owner_name = ""
        restarted.handle_update({"message": {"chat": {"id": 42}, "text": "Haidi"}})

        self.assertIn("Tiket Deposit Dibuat", sent[-1])
        self.assertEqual([(200000, "BCA", "Haidi")], deposits)

    def test_catalog_numbering_survives_restart(self) -> None:
        rows = [product("xl10", "XL 10.000", brand="XL"), product("tsel10", "Telkomsel 10.000")]
        service = self.service(rows)
        first, _ = self.bot(service)
        first.handle_update({"message": {"chat": {"id": 43}, "text": "/produk"}})
        expected = first._catalog_numbers[43][0]["buyer_sku_code"]

        restarted, sent = self.bot(service)
        restarted.handle_update({"message": {"chat": {"id": 43}, "text": "1"}})

        self.assertIn("Produk dipilih", sent[-1])
        self.assertEqual(expected, restarted._selected_products[43]["buyer_sku_code"])

    def test_selection_is_isolated_per_chat(self) -> None:
        rows = [product("tsel10", "Telkomsel 10.000"), product("pln50", "Token PLN 50", category="PLN", brand="PLN")]
        bot, sent = self.bot(self.service(rows))
        bot.handle_update({"message": {"chat": {"id": 51}, "text": "/pilih tsel10"}})
        bot.handle_update({"message": {"chat": {"id": 52}, "text": "/pilih pln50"}})
        bot.handle_update({"message": {"chat": {"id": 51}, "text": "081234567890"}})
        bot.handle_update({"message": {"chat": {"id": 52}, "text": "530000000001"}})
        self.pay(bot, 51)
        self.pay(bot, 52)

        skus = {item["sku"] for item in bot.service.digiflazz.created}
        self.assertEqual({"tsel10", "pln50"}, skus)

    def test_duplicate_telegram_update_creates_only_one_order(self) -> None:
        service = self.service([product("tsel10", "Telkomsel 10.000")])
        bot, _ = self.bot(service)
        update = {"update_id": 777, "message": {"chat": {"id": 61}, "text": "/beli tsel10 081234567890"}}

        bot.handle_update(update)
        bot.handle_update(update)

        self.assertEqual(1, len(service.digiflazz.created))

    def test_duplicate_update_dedup_survives_restart(self) -> None:
        service = self.service([product("tsel10", "Telkomsel 10.000")])
        first, _ = self.bot(service)
        update = {"update_id": 778, "message": {"chat": {"id": 62}, "text": "/beli tsel10 081234567890"}}
        first.handle_update(update)

        restarted, _ = self.bot(service)
        restarted.handle_update(update)

        self.assertEqual(1, len(service.digiflazz.created))

    def test_duplicate_callback_does_not_repeat_order(self) -> None:
        service = self.service([product("tsel10", "Telkomsel 10.000")])
        bot, _ = self.bot(service)
        bot._selected_products[63] = product("tsel10", "Telkomsel 10.000")
        callback = {
            "update_id": 779,
            "callback_query": {"id": "cb-1", "data": "/beli tsel10 081234567890", "message": {"chat": {"id": 63}}},
        }

        bot.handle_update(callback)
        bot.handle_update(callback)

        self.assertEqual(1, len(service.digiflazz.created))

    def test_failed_order_releases_dedupe_marker_for_retry(self) -> None:
        service = self.service([product("tsel10", "Telkomsel 10.000")])
        original = service.digiflazz.create_transaction
        attempts = 0

        def flaky(sku: str, customer_no: str, ref_id: str, testing: bool = False) -> dict[str, object]:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("provider sementara gagal")
            return original(sku, customer_no, ref_id, testing=testing)

        service.digiflazz.create_transaction = flaky  # type: ignore[method-assign]
        bot, sent = self.bot(service)
        update = {"update_id": 780, "message": {"chat": {"id": 64}, "text": "/beli tsel10 081234567890"}}
        retry = {"update_id": 781, "message": {"chat": {"id": 64}, "text": "/beli tsel10 081234567890"}}

        bot.handle_update(update)
        bot.service.digiflazz.price_list = lambda code=None: [product("tsel10", "Telkomsel 10.000")]  # type: ignore[assignment]
        bot.handle_update(retry)

        self.assertEqual(2, attempts)
        self.assertIn("Pesanan Dibuat", sent[-1])

    def test_expiry_clears_persisted_selection(self) -> None:
        service = self.service([product("tsel10", "Telkomsel 10.000")])
        bot, sent = self.bot(service)
        bot.handle_update({"message": {"chat": {"id": 65}, "text": "/pilih tsel10"}})
        bot._state_last_seen[65] = 0.0
        bot.cleanup_expired_state(now=bot.STATE_TTL_SECONDS + 1)

        restarted, sent = self.bot(service)
        restarted.handle_update({"message": {"chat": {"id": 65}, "text": "081234567890"}})

        self.assertEqual([], service.digiflazz.created)
        self.assertNotIn("Pesanan Dibuat", sent[-1] if sent else "")


if __name__ == "__main__":
    unittest.main()
