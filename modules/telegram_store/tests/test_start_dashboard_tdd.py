from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.telegram_store.bot import (
    BOT_COMMANDS,
    MENU_KEYBOARD,
    TelegramStoreBot,
    bot_commands,
    format_start_dashboard,
)
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product
from modules.telegram_store.tests.test_telegram_store import FakeResponse

CHAT_ID = 996_001
REMOVED_COMMANDS = ("perintah", "angka", "cekstatus", "mode", "health", "prod", "sandbox")


class DashboardProvider(ScriptedProvider):
    def __init__(self, balance: int = 1_000_000) -> None:
        super().__init__(
            [[
                product("tsel10", "Telkomsel 10.000", price=10_000),
                product("tsel25", "Telkomsel 25.000", price=25_000),
            ]],
            balance=balance,
        )
        self.balance_error: Exception | None = None
        self.price_error: Exception | None = None

    def balance(self) -> int:
        if self.balance_error is not None:
            raise self.balance_error
        return self.balance_value

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        if self.price_error is not None:
            raise self.price_error
        return super().price_list(code)


class StartDashboardTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = DashboardProvider()
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def click(self, data: str, markup: dict[str, object] | None = None) -> None:
        message: dict[str, object] = {"message_id": 9, "chat": {"id": CHAT_ID}}
        if markup is not None:
            message["reply_markup"] = markup
        self.bot.handle_update(
            {"callback_query": {"id": f"cb-{len(self.sent)}", "data": data, "message": message}}
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def buttons(self) -> dict[str, str]:
        markup = self.sent[-1][2] or {}
        return {
            str(button["text"]): str(button["callback_data"])
            for row in markup.get("inline_keyboard", [])
            for button in row
        }

    def test_start_shows_balance_then_products(self) -> None:
        self.send("/start")

        text = self.last_text()
        self.assertIn("Selamat datang", text)
        self.assertIn("<b>Saldo</b>", text)
        self.assertIn("Rp 1.000.000", text)
        self.assertIn("<b>Pilih Produk</b>", text)
        self.assertIn("Telkomsel 10K", text)
        self.assertIn("Telkomsel 25K", text)
        self.assertLess(text.index("<b>Saldo</b>"), text.index("<b>Pilih Produk</b>"))

    def test_start_numbers_are_tappable_and_select_product(self) -> None:
        self.send("/start")
        buttons = self.buttons()

        self.assertEqual("v1:item:1", buttons.get("Telkomsel 10K"))
        self.assertEqual("v1:item:2", buttons.get("Telkomsel 25K"))
        self.assertEqual("/tambahsaldo", buttons.get("Tambah Saldo"))

        self.click("1")

        self.assertIn("Produk dipilih", self.last_text())
        self.assertIn("Telkomsel 10K", self.last_text())
        self.assertEqual(
            "tsel10", self.bot._selected_products[CHAT_ID]["buyer_sku_code"]
        )

    def test_number_button_switches_product_even_after_a_selection(self) -> None:
        # Regression: a tapped number must never be mistaken for a customer
        # number just because a product was selected earlier.
        self.send("/start")
        self.click("1")
        self.send("/start")

        self.click("2")

        self.assertIn("Produk dipilih", self.last_text())
        self.assertIn("Telkomsel 25K", self.last_text())
        self.assertEqual(
            "tsel25", self.bot._selected_products[CHAT_ID]["buyer_sku_code"]
        )
        self.assertEqual([], self.provider.created)

    def test_tapping_another_number_while_selected_does_not_place_order(self) -> None:
        self.send("/start")
        self.click("1")

        # The dashboard buttons stay visible in chat history; tapping 2 must
        # switch the product, not be read as the customer number "2".
        self.click("2")

        self.assertIn("Produk dipilih", self.last_text())
        self.assertIn("Telkomsel 25K", self.last_text())
        self.assertEqual([], self.provider.created)

    def test_typed_number_after_selection_is_still_a_customer_number(self) -> None:
        self.send("/start")
        self.click("1")

        self.send("081234554320")
        self.click("v1:pay")

        self.assertIn("<b>Pesanan Dibuat</b>", self.last_text())
        self.assertEqual(1, len(self.provider.created))

    def test_expired_dashboard_number_asks_to_reopen_start(self) -> None:
        self.send("/start")
        # Simulate the 30-minute state TTL dropping the cached catalog,
        # including the copy persisted in the state store.
        self.bot._catalog_numbers.pop(CHAT_ID, None)
        self.bot._drop_state(CHAT_ID, "catalog")

        self.click("1")

        self.assertIn("/start", self.last_text())
        self.assertEqual([], self.provider.created)

    def test_start_keeps_working_when_balance_fails(self) -> None:
        self.provider.balance_error = RuntimeError("provider down")

        self.send("/start")

        text = self.last_text()
        self.assertIn("<b>Saldo</b>", text)
        self.assertIn("tidak tersedia", text)
        self.assertIn("Telkomsel 10K", text)

    def test_start_keeps_balance_when_products_fail(self) -> None:
        self.provider.price_error = RuntimeError("pricelist down")

        self.send("/start")

        text = self.last_text()
        self.assertIn("Rp 1.000.000", text)
        self.assertIn("Daftar produk gagal dimuat", text)
        self.assertEqual("/tambahsaldo", self.buttons().get("Tambah Saldo"))

    def test_start_uses_cached_catalog_when_provider_fails(self) -> None:
        class Catalog:
            def get_all(self) -> list[dict[str, object]]:
                return [product("tsel10", "Telkomsel 10.000", price=10_000)]

            def get_all_fresh(self) -> list[dict[str, object]]:
                return []

            def replace_all(self, items: list[dict[str, object]]) -> None:
                raise AssertionError("tidak boleh menulis cache saat provider gagal")

        self.service.catalog = Catalog()  # type: ignore[assignment]
        self.provider.price_error = RuntimeError("pricelist down")

        self.send("/start")

        self.assertIn("Telkomsel 10K", self.last_text())
        self.assertIn("Rp 1.000.000", self.last_text())

    def test_start_does_not_expose_removed_menu_entries(self) -> None:
        self.send("/start")

        callbacks = set(self.buttons().values())
        for command in REMOVED_COMMANDS:
            self.assertNotIn(f"/{command}", callbacks)

    def test_help_opens_the_same_dashboard(self) -> None:
        self.send("/start")
        start_text = self.last_text()
        start_buttons = self.buttons()

        self.send("/help")

        self.assertEqual(start_text, self.last_text())
        self.assertEqual(start_buttons, self.buttons())

    def test_legacy_perintah_opens_dashboard(self) -> None:
        self.send("/perintah")

        self.assertIn("<b>Saldo</b>", self.last_text())
        self.assertIn("Telkomsel 10K", self.last_text())


class CommandRegistryTddTests(unittest.TestCase):
    def test_registered_commands_are_only_start_produk_tambahsaldo(self) -> None:
        commands = [item["command"] for item in BOT_COMMANDS]

        self.assertEqual(["start", "produk", "tambahsaldo"], commands)

    def test_removed_commands_are_not_registered(self) -> None:
        commands = {item["command"] for item in BOT_COMMANDS}

        for command in REMOVED_COMMANDS:
            self.assertNotIn(command, commands)

    def test_menu_keyboard_only_has_current_entries(self) -> None:
        callbacks = [
            button["callback_data"]
            for row in MENU_KEYBOARD["inline_keyboard"]
            for button in row
        ]

        self.assertEqual(["/produk", "/tambahsaldo"], callbacks)

    def test_every_menu_button_is_a_registered_command(self) -> None:
        registered = {f"/{item['command']}" for item in BOT_COMMANDS}
        callbacks = {
            button["callback_data"]
            for row in MENU_KEYBOARD["inline_keyboard"]
            for button in row
        }

        self.assertTrue(registered.issuperset(callbacks))
        self.assertIn("/start", registered)

    def test_locked_mode_does_not_change_the_minimal_command_set(self) -> None:
        self.assertEqual(
            ["start", "produk", "tambahsaldo"],
            [item["command"] for item in bot_commands(locked_mode=True)],
        )


class DashboardFormatterTests(unittest.TestCase):
    def test_formatter_renders_balance_and_numbered_products(self) -> None:
        text = format_start_dashboard(
            1_250_000,
            [{**product("tsel10", "Telkomsel 10.000", price=10_000), "sale_price": 11_100}],
            bot_username="@hn_assistent_bot",
        )

        self.assertIn("Selamat datang di @hn_assistent_bot", text)
        self.assertIn("<b>Saldo</b>", text)
        self.assertIn("Rp 1.250.000", text)
        self.assertIn("1. <b>Telkomsel 10K</b>", text)
        self.assertIn("Rp 11.100", text)

    def test_formatter_handles_missing_balance(self) -> None:
        text = format_start_dashboard(None, [], bot_username="@bot")

        self.assertIn("tidak tersedia", text)
        self.assertIn("Belum ada produk yang bisa ditampilkan", text)

    def test_formatter_escapes_product_names(self) -> None:
        text = format_start_dashboard(
            None,
            [product("x", "<script>alert(1)</script>")],
            bot_username="@bot",
        )

        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)


class StaleMenuRefreshTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(self.provider)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.api_calls: list[tuple[str, dict[str, object]]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
            api_call=lambda method, payload: self.api_calls.append((method, payload)) or {},
        )

    def test_old_mode_menu_is_replaced_with_current_menu(self) -> None:
        old_markup = {
            "inline_keyboard": [
                [{"text": "Mode Transaksi", "callback_data": "/mode"}],
                [{"text": "Cek Status", "callback_data": "/cekstatus"}],
            ]
        }
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": "cb-1",
                    "data": "/mode",
                    "message": {
                        "message_id": 55,
                        "chat": {"id": CHAT_ID},
                        "reply_markup": old_markup,
                    },
                }
            }
        )

        edits = [payload for method, payload in self.api_calls if method == "editMessageReplyMarkup"]
        self.assertEqual(1, len(edits))
        callbacks = [
            button["callback_data"]
            for row in edits[0]["reply_markup"]["inline_keyboard"]
            for button in row
        ]
        self.assertEqual(["/produk", "/tambahsaldo"], callbacks)


if __name__ == "__main__":
    unittest.main()
