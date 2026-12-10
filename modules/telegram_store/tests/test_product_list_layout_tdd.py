from __future__ import annotations

import unittest

from modules.telegram_store.bot import (
    TelegramStoreBot,
    format_product_list,
    format_start_dashboard,
)
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 999_401


class ProductListLayoutTddTests(unittest.TestCase):
    """Daftar produk cukup nomor menu, nama produk, dan harga jual.

    Kode SKU (buyer_sku_code) serta baris brand/kategori tidak lagi
    ditampilkan supaya daftar lebih ringkas dan mudah dipindai.
    """

    def setUp(self) -> None:
        self.provider = ScriptedProvider(
            [[product("byu10", "by.U 10.000", brand="by.U", price=10_000)]],
            balance=0,
        )
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=TelegramStoreService(self.provider),
            bot_username="@hn_assistent_bot",
            send_message=lambda c, t, m=None: self.sent.append((c, t, m)),
            answer_callback_query=lambda q: None,
            mode="sandbox",
        )

    def test_product_list_has_number_name_and_sale_price_only(self) -> None:
        text = format_product_list(
            [{**product("byu10", "by.U 10.000", brand="by.U"), "sale_price": 11_438}]
        )

        self.assertIn("1. <b>by.U 10.000</b>", text)
        self.assertIn("Rp 11.438", text)
        self.assertNotIn("byu10", text)
        self.assertNotIn("<code>", text)
        self.assertNotIn("\u2022", text)

    def test_product_list_does_not_leak_sku_or_brand_lines(self) -> None:
        text = format_product_list(
            [
                {**product("tsel10", "Telkomsel 10.000"), "sale_price": 11_100},
                {**product("tsel25", "Telkomsel 25.000"), "sale_price": 27_750},
            ]
        )

        self.assertNotIn("tsel10", text)
        self.assertNotIn("tsel25", text)
        self.assertNotIn("TELKOMSEL", text)
        self.assertIn("2. <b>Telkomsel 25.000</b>", text)
        self.assertIn("Rp 27.750", text)

    def test_start_dashboard_products_have_no_sku_or_brand_line(self) -> None:
        text = format_start_dashboard(
            0,
            [{**product("byu10", "by.U 10.000", brand="by.U"), "sale_price": 11_438}],
            bot_username="@hn_assistent_bot",
        )

        self.assertIn("1. <b>by.U 10.000</b>", text)
        self.assertIn("Rp 11.438", text)
        self.assertNotIn("byu10", text)
        self.assertNotIn("\u2022", text)
        product_section = text.split("<b>Pilih Produk</b>", 1)[1]
        self.assertNotIn("<code>", product_section)

    def test_slash_produk_reply_matches_compact_layout(self) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/produk"}})

        text = self.sent[-1][1]
        self.assertIn("1. <b>by.U 10.000</b>", text)
        self.assertNotIn("byu10", text)
        self.assertNotIn("<code>", text)

    def test_start_reply_matches_compact_layout(self) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        text = self.sent[-1][1]
        self.assertIn("1. <b>by.U 10.000</b>", text)
        self.assertNotIn("byu10", text)
        product_section = text.split("<b>Pilih Produk</b>", 1)[1]
        self.assertNotIn("<code>", product_section)

    def test_selection_confirmation_hides_sku_code(self) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "1"}})

        text = self.sent[-1][1]
        self.assertIn("Produk dipilih: <b>by.U 10.000</b>", text)
        self.assertIn("Rp 11.100", text)
        self.assertNotIn("byu10", text)
        self.assertNotIn("SKU", text)


if __name__ == "__main__":
    unittest.main()
