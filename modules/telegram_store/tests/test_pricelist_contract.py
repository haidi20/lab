from __future__ import annotations

import hashlib
import tempfile
import time
import unittest
from pathlib import Path

from modules.telegram_store import DigiflazzClient, TelegramStoreBot, TelegramStoreService
from modules.telegram_store.catalog import SQLiteProductCatalog


PRODUCT_URL = "https://api.digiflazz.com/v1/price-list"


def sign_for(username: str, key: str, salt: str) -> str:
    return hashlib.md5(f"{username}{key}{salt}".encode()).hexdigest()


class RecordingTransport:
    def __init__(self, response: dict[str, object]) -> None:
        self.response = response
        self.calls: list[tuple[str, str, dict[str, object]]] = []

    def __call__(self, method: str, url: str, payload: dict[str, object]) -> dict[str, object]:
        self.calls.append((method, url, payload))
        return self.response


def product(
    sku: str,
    name: str,
    category: str = "Pulsa",
    brand: str = "TELKOMSEL",
    price: int = 10_000,
    buyer_status: bool = True,
    seller_status: bool = True,
) -> dict[str, object]:
    return {
        "buyer_sku_code": sku,
        "product_name": name,
        "category": category,
        "brand": brand,
        "seller_name": "Digiflazz",
        "price": price,
        "buyer_product_status": buyer_status,
        "seller_product_status": seller_status,
    }


class ScriptedProvider:
    def __init__(self, results: list[object]) -> None:
        self.results = list(results)
        self.calls: list[str | None] = []

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        self.calls.append(code)
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return [dict(item) for item in result]


class DigiflazzPriceListContractTests(unittest.TestCase):
    def build(self, response: dict[str, object]) -> tuple[DigiflazzClient, RecordingTransport]:
        transport = RecordingTransport(response)
        client = DigiflazzClient(
            username="zowije",
            api_key="production-key",
            transport=transport,
            development_key="development-key",
        )
        return client, transport

    def test_price_list_uses_prepaid_command(self) -> None:
        client, transport = self.build({"data": []})
        client.price_list()
        self.assertEqual("prepaid", transport.calls[0][2]["cmd"])

    def test_price_list_signature_uses_pricelist_salt(self) -> None:
        client, transport = self.build({"data": []})
        client.price_list()
        self.assertEqual(
            sign_for("zowije", "production-key", "pricelist"),
            transport.calls[0][2]["sign"],
        )

    def test_price_list_in_sandbox_uses_production_credentials(self) -> None:
        # price-list hanya menerima username + production key, walaupun bot
        # sedang mode sandbox. Development key ditolak rc=41 (Signature salah).
        client, transport = self.build({"data": []})
        client.set_mode("sandbox", allow_production_username=True)
        client.price_list()
        payload = transport.calls[0][2]
        self.assertEqual("zowije", payload["username"])
        self.assertEqual(
            sign_for("zowije", "production-key", "pricelist"),
            payload["sign"],
        )

    def test_price_list_in_sandbox_ignores_explicit_sandbox_username(self) -> None:
        transport = RecordingTransport({"data": []})
        client = DigiflazzClient(
            username="zowije",
            api_key="production-key",
            transport=transport,
            development_key="development-key",
            sandbox_username="sandbox-user",
        )
        client.set_mode("sandbox")
        client.price_list()
        payload = transport.calls[0][2]
        self.assertEqual("zowije", payload["username"])
        self.assertEqual(
            sign_for("zowije", "production-key", "pricelist"),
            payload["sign"],
        )

    def test_price_list_returns_to_production_key_after_mode_switch(self) -> None:
        client, transport = self.build({"data": []})
        client.set_mode("sandbox", allow_production_username=True)
        client.set_mode("prod")
        client.price_list()
        self.assertEqual(
            sign_for("zowije", "production-key", "pricelist"),
            transport.calls[-1][2]["sign"],
        )

    def test_price_list_omits_code_when_not_requested(self) -> None:
        client, transport = self.build({"data": []})
        client.price_list()
        self.assertNotIn("code", transport.calls[0][2])

    def test_price_list_sends_code_filter(self) -> None:
        client, transport = self.build({"data": []})
        client.price_list("tsel10")
        self.assertEqual("tsel10", transport.calls[0][2]["code"])

    def test_price_list_posts_to_http_endpoint(self) -> None:
        client, transport = self.build({"data": []})
        client.price_list()
        self.assertEqual("POST", transport.calls[0][0])
        self.assertEqual(PRODUCT_URL, transport.calls[0][1])

    def test_price_list_returns_payload_rows(self) -> None:
        rows = [product("tsel10", "Telkomsel 10.000")]
        client, _ = self.build({"data": rows})
        self.assertEqual(rows, client.price_list())

    def test_price_list_returns_empty_for_null_payload(self) -> None:
        client, _ = self.build({"data": None})
        self.assertEqual([], client.price_list())

    def test_price_list_raises_on_signature_rejection(self) -> None:
        client, _ = self.build({"data": {"rc": "41", "message": "Signature Anda salah"}})
        with self.assertRaises(RuntimeError) as context:
            client.price_list()
        self.assertIn("Signature Anda salah", str(context.exception))

    def test_price_list_raises_on_rate_limit(self) -> None:
        client, _ = self.build(
            {
                "data": {
                    "rc": "83",
                    "message": "Anda telah mencapai limitasi pengecekan pricelist",
                }
            }
        )
        with self.assertRaises(RuntimeError) as context:
            client.price_list()
        self.assertIn("limitasi pengecekan pricelist", str(context.exception))

    def test_price_list_raises_generic_message_when_payload_has_no_message(self) -> None:
        client, _ = self.build({"data": {"rc": "00"}})
        with self.assertRaises(RuntimeError) as context:
            client.price_list()
        self.assertIn("daftar harga", str(context.exception))


class CatalogFreshnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "products.sqlite3"
        self.catalog = SQLiteProductCatalog(self.path, ttl_seconds=300)

    def tearDown(self) -> None:
        self.catalog.connection.close()
        self.directory.cleanup()

    def age_catalog(self, seconds: int) -> None:
        with self.catalog.connection:
            self.catalog.connection.execute(
                "UPDATE products SET updated_at = ?",
                (int(time.time()) - seconds,),
            )

    def test_empty_catalog_has_no_fresh_products(self) -> None:
        self.assertEqual([], self.catalog.get_all())
        self.assertEqual([], self.catalog.get_all_fresh())

    def test_recent_catalog_is_fresh(self) -> None:
        self.catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
        self.assertEqual(1, len(self.catalog.get_all_fresh()))

    def test_catalog_older_than_ttl_is_stale(self) -> None:
        self.catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
        self.age_catalog(301)
        self.assertEqual([], self.catalog.get_all_fresh())
        self.assertEqual(1, len(self.catalog.get_all()))

    def test_catalog_regains_freshness_after_replace(self) -> None:
        self.catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
        self.age_catalog(301)
        self.catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
        self.assertEqual(1, len(self.catalog.get_all_fresh()))

    def test_replace_all_drops_removed_products(self) -> None:
        self.catalog.replace_all(
            [product("tsel10", "Telkomsel 10.000"), product("tsel20", "Telkomsel 20.000")]
        )
        self.catalog.replace_all([product("tsel20", "Telkomsel 20.000")])
        skus = [item["buyer_sku_code"] for item in self.catalog.get_all()]
        self.assertEqual(["tsel20"], skus)


class ServiceCatalogFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "products.sqlite3"
        self.catalog = SQLiteProductCatalog(self.path, ttl_seconds=300)

    def tearDown(self) -> None:
        self.catalog.connection.close()
        self.directory.cleanup()

    def test_fresh_cache_skips_provider(self) -> None:
        self.catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
        provider = ScriptedProvider([[]])
        service = TelegramStoreService(provider, catalog=self.catalog)
        products = service.list_products()
        self.assertEqual(1, len(products))
        self.assertEqual([], provider.calls)

    def test_empty_cache_fetches_from_provider_and_persists(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        service = TelegramStoreService(provider, catalog=self.catalog)
        products = service.list_products()
        self.assertEqual(1, len(products))
        self.assertEqual(1, len(provider.calls))
        self.assertEqual(1, len(self.catalog.get_all()))

    def test_stale_cache_refetches_from_provider(self) -> None:
        self.catalog.replace_all([product("old1", "Produk Lama")])
        with self.catalog.connection:
            self.catalog.connection.execute(
                "UPDATE products SET updated_at = ?", (int(time.time()) - 400,)
            )
        provider = ScriptedProvider([[product("new1", "Produk Baru")]])
        service = TelegramStoreService(provider, catalog=self.catalog)
        products = service.list_products()
        self.assertEqual(["new1"], [item["buyer_sku_code"] for item in products])
        self.assertEqual(1, len(provider.calls))

    def test_rate_limit_falls_back_to_stale_cache(self) -> None:
        self.catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
        with self.catalog.connection:
            self.catalog.connection.execute(
                "UPDATE products SET updated_at = ?", (int(time.time()) - 400,)
            )
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        service = TelegramStoreService(provider, catalog=self.catalog)
        products = service.list_products()
        self.assertEqual(1, len(products))

    def test_rate_limit_surfaces_error_when_cache_missing(self) -> None:
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        service = TelegramStoreService(provider, catalog=self.catalog)
        with self.assertRaises(RuntimeError) as context:
            service.list_products()
        self.assertIn("limitasi", str(context.exception))

    def test_rate_limit_surfaces_error_without_catalog(self) -> None:
        provider = ScriptedProvider([RuntimeError("Signature Anda salah")])
        service = TelegramStoreService(provider)
        with self.assertRaises(RuntimeError):
            service.list_products()

    def test_empty_provider_without_cache_returns_empty_list(self) -> None:
        provider = ScriptedProvider([[]])
        service = TelegramStoreService(provider, catalog=self.catalog)
        self.assertEqual([], service.list_products())

    def test_second_call_serves_cache_after_successful_fetch(self) -> None:
        provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")], RuntimeError("limitasi")]
        )
        service = TelegramStoreService(provider, catalog=self.catalog)
        service.list_products()
        products = service.list_products()
        self.assertEqual(1, len(products))
        self.assertEqual(1, len(provider.calls))

    def test_empty_provider_result_does_not_wipe_cache(self) -> None:
        self.catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
        with self.catalog.connection:
            self.catalog.connection.execute(
                "UPDATE products SET updated_at = ?", (int(time.time()) - 400,)
            )
        provider = ScriptedProvider([[]])
        service = TelegramStoreService(provider, catalog=self.catalog)
        products = service.list_products()
        self.assertEqual(1, len(products))
        self.assertEqual(1, len(self.catalog.get_all()))

    def test_service_works_without_catalog(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        service = TelegramStoreService(provider)
        self.assertEqual(1, len(service.list_products()))


class ProductFilteringTests(unittest.TestCase):
    def build(self, rows: list[dict[str, object]], markup: int = 0) -> TelegramStoreService:
        return TelegramStoreService(ScriptedProvider([rows]), markup_percent=markup)

    def test_inactive_products_are_excluded(self) -> None:
        rows = [
            product("tsel10", "Telkomsel 10.000"),
            product("tsel20", "Telkomsel 20.000", buyer_status=False),
            product("tsel30", "Telkomsel 30.000", seller_status=False),
        ]
        products = self.build(rows).list_products()
        self.assertEqual(["tsel10"], [item["buyer_sku_code"] for item in products])

    def test_blocked_skus_are_excluded(self) -> None:
        rows = [
            product("tsel10", "Telkomsel 10.000"),
            product("free10", "Free Fire 10"),
            product("ml10", "Mobile Legends 10"),
            product("kvision30d", "K-Vision 30 Hari"),
        ]
        products = self.build(rows).list_products()
        self.assertEqual(["tsel10"], [item["buyer_sku_code"] for item in products])

    def test_blocked_mobile_brands_are_excluded(self) -> None:
        rows = [
            product("tsel10", "Telkomsel 10.000"),
            product("ax10", "Axis 10.000", brand="AXIS"),
            product("xl10", "XL 10.000", brand="XL"),
        ]
        products = self.build(rows).list_products()
        self.assertEqual(["tsel10"], [item["buyer_sku_code"] for item in products])

    def test_query_matches_name_brand_and_sku(self) -> None:
        rows = [
            product("tsel10", "Telkomsel 10.000"),
            product("pln20", "Token PLN 20.000", category="PLN", brand="PLN"),
        ]
        service = self.build(rows)
        self.assertEqual(["pln20"], [item["buyer_sku_code"] for item in service.list_products("pln")])
        self.assertEqual(["tsel10"], [item["buyer_sku_code"] for item in service.list_products("TELKOMSEL")])

    def test_limit_caps_returned_rows(self) -> None:
        rows = [product(f"tsel{i}", f"Telkomsel {i}") for i in range(1, 16)]
        products = self.build(rows).list_products(limit=3)
        self.assertEqual(3, len(products))

    def test_sale_price_applies_tax_and_markup(self) -> None:
        rows = [product("tsel10", "Telkomsel 10.000", price=10_000)]
        products = self.build(rows, markup=10).list_products()
        self.assertEqual(12_210, products[0]["sale_price"])

    def test_sale_price_is_never_below_taxed_price(self) -> None:
        rows = [product("tsel10", "Telkomsel 10.000", price=10_000)]
        products = self.build(rows, markup=0).list_products()
        self.assertEqual(11_100, products[0]["sale_price"])


class BotProductCommandTests(unittest.TestCase):
    def build_bot(self, service: TelegramStoreService) -> tuple[TelegramStoreBot, list[tuple[str, dict[str, object] | None]]]:
        sent: list[tuple[str, dict[str, object] | None]] = []
        bot = TelegramStoreBot(
            token="test-token",
            service=service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: sent.append((text, reply_markup)),
            answer_callback_query=lambda callback_query_id: None,
        )
        return bot, sent

    def catalog_path(self) -> tuple[tempfile.TemporaryDirectory, SQLiteProductCatalog]:
        directory = tempfile.TemporaryDirectory()
        return directory, SQLiteProductCatalog(Path(directory.name) / "products.sqlite3", ttl_seconds=300)

    def test_produk_renders_catalog(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        bot, sent = self.build_bot(TelegramStoreService(provider))
        bot.handle_update({"message": {"chat": {"id": 501}, "text": "/produk"}})
        self.assertIn("Daftar Produk", sent[-1][0])
        self.assertIsNotNone(sent[-1][1])

    def test_produk_reports_provider_error_instead_of_empty_message(self) -> None:
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        bot, sent = self.build_bot(TelegramStoreService(provider))
        bot.handle_update({"message": {"chat": {"id": 502}, "text": "/produk"}})
        self.assertIn("Daftar produk gagal dimuat", sent[-1][0])
        self.assertIn("limitasi pengecekan pricelist", sent[-1][0])
        self.assertNotIn("Produk tidak ditemukan", sent[-1][0])

    def test_produk_serves_stale_catalog_during_rate_limit(self) -> None:
        directory, catalog = self.catalog_path()
        try:
            catalog.replace_all([product("tsel10", "Telkomsel 10.000")])
            with catalog.connection:
                catalog.connection.execute(
                    "UPDATE products SET updated_at = ?", (int(time.time()) - 400,)
                )
            provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
            bot, sent = self.build_bot(TelegramStoreService(provider, catalog=catalog))
            bot.handle_update({"message": {"chat": {"id": 503}, "text": "/produk"}})
            self.assertIn("Daftar Produk", sent[-1][0])
        finally:
            catalog.connection.close()
            directory.cleanup()

    def test_produk_reports_unknown_keyword_as_empty(self) -> None:
        provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        bot, sent = self.build_bot(TelegramStoreService(provider))
        bot.handle_update({"message": {"chat": {"id": 504}, "text": "/produk tidakadaproduk"}})
        self.assertIn("Produk tidak ditemukan", sent[-1][0])

    def test_pilih_reports_provider_error(self) -> None:
        provider = ScriptedProvider([RuntimeError("limitasi pengecekan pricelist")])
        bot, sent = self.build_bot(TelegramStoreService(provider))
        bot.handle_update({"message": {"chat": {"id": 505}, "text": "/pilih tsel10"}})
        self.assertIn("Daftar produk gagal dimuat", sent[-1][0])


if __name__ == "__main__":
    unittest.main()
