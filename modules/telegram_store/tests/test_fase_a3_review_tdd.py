from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import (
    TelegramStoreBot,
    format_customer_no,
    review_order_text,
)
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 977_001
OTHER_CHAT_ID = 977_002
CUSTOMER_NO = "081234554320"

PAY = "\u2705 Bayar sekarang"
AMEND = "\u270f\ufe0f Ubah nomor"
ABORT = "\u274c Batalkan"

class ReviewConfirmTddTests(unittest.TestCase):
    """Nomor tujuan hanya memotong saldo setelah konfirmasi eksplisit."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "store.sqlite3"
        self.store = SQLiteOrderStore(self.path)
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = self.make_bot()

    def make_bot(self) -> TelegramStoreBot:
        return TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, markup=None: self.sent.append(
                (chat_id, text, markup)
            ),
            answer_callback_query=lambda query_id: None,
            update_offset_store=self.store,
        )

    def send(self, text: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update({"message": {"chat": {"id": chat_id}, "text": text}})

    def click(self, data: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"message_id": 91, "chat": {"id": chat_id}},
                }
            }
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def last_markup(self) -> dict[str, object]:
        return self.sent[-1][2] or {}

    def buttons(self) -> list[dict[str, str]]:
        return [
            button
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]

    def labels(self) -> list[str]:
        return [str(button.get("text")) for button in self.buttons()]

    def press(self, label: str, chat_id: int = CHAT_ID) -> None:
        for button in self.buttons():
            if str(button.get("text")) == label:
                self.click(str(button["callback_data"]), chat_id=chat_id)
                return
        self.fail(f"Tombol {label!r} tidak ada. Tombol sekarang: {self.labels()}")

    def select_first_product(self, chat_id: int = CHAT_ID) -> None:
        self.click("/produk", chat_id=chat_id)
        self.press("Telkomsel 10K", chat_id=chat_id)

    def test_plain_text_opens_review_and_does_not_create_order(self) -> None:
        self.select_first_product()

        self.send(CUSTOMER_NO)

        text = self.last_text()
        self.assertIn("Konfirmasi pesanan", text)
        self.assertIn("Telkomsel 10K", text)
        self.assertEqual([], self.provider.created)
        self.assertEqual([], self.store.find_all())

    def test_review_groups_customer_number_for_typo_check(self) -> None:
        self.select_first_product()

        self.send(CUSTOMER_NO)

        self.assertIn("0812 3455 4320", self.last_text())
        self.assertIn("Nomor tujuan", self.last_text())

    def test_review_shows_same_total_as_product_price(self) -> None:
        self.select_first_product()
        price_line = [line for line in self.last_text().splitlines() if "Rp" in line][0]

        self.send(CUSTOMER_NO)

        total_line = [
            line for line in self.last_text().splitlines() if line.startswith("Total")
        ][0]
        self.assertEqual(1, total_line.count("Rp"))
        self.assertEqual(price_line.split("Rp")[1], total_line.split("Rp")[1])

    def test_review_has_pay_amend_abort_buttons(self) -> None:
        self.select_first_product()

        self.send(CUSTOMER_NO)

        self.assertEqual([PAY, AMEND, ABORT], self.labels())
        callbacks = [str(button["callback_data"]) for button in self.buttons()]
        self.assertEqual(["v1:pay", "v1:edit", "v1:cancel"], callbacks)

    def test_pay_creates_order_and_shows_invoice(self) -> None:
        self.select_first_product()
        self.send(CUSTOMER_NO)

        self.press(PAY)

        text = self.last_text()
        self.assertIn("<b>Pesanan Dibuat</b>", text)
        self.assertIn("Invoice: <code>", text)
        self.assertEqual(1, len(self.provider.created))
        self.assertEqual(CUSTOMER_NO, self.provider.created[0]["customer_no"])

    def test_order_result_offers_status_buy_again_and_menu(self) -> None:
        self.select_first_product()
        self.send(CUSTOMER_NO)

        self.press(PAY)

        callbacks = [str(button["callback_data"]) for button in self.buttons()]
        invoice = self.last_text().split("Invoice: <code>", 1)[1].split("</code>", 1)[0]
        self.assertIn(f"/status {invoice}", callbacks)
        self.assertIn("/produk", callbacks)
        self.assertIn("/start", callbacks)

    def test_double_pay_tap_only_creates_one_order(self) -> None:
        self.select_first_product()
        self.send(CUSTOMER_NO)

        self.press(PAY)
        self.click("v1:pay")

        self.assertEqual(1, len(self.provider.created))

    def test_amend_clears_pending_number_but_keeps_product(self) -> None:
        self.select_first_product()
        self.send(CUSTOMER_NO)

        self.press(AMEND)

        self.assertIn("Kirim nomor tujuan", self.last_text())
        self.assertIn(CHAT_ID, self.bot._selected_products)
        self.assertNotIn(CHAT_ID, self.bot._pending_orders)
        self.assertEqual([], self.provider.created)

    def test_abort_clears_product_and_returns_to_dashboard(self) -> None:
        self.select_first_product()
        self.send(CUSTOMER_NO)

        self.press(ABORT)

        self.assertIn("Pilihan dibatalkan", self.last_text())
        self.assertNotIn(CHAT_ID, self.bot._selected_products)
        self.assertNotIn(CHAT_ID, self.bot._pending_orders)
        self.assertEqual([], self.provider.created)

    def test_invalid_number_still_stops_before_review(self) -> None:
        self.select_first_product()

        self.send("12345")

        self.assertIn("Pesanan gagal", self.last_text())
        self.assertIn("Format nomor HP tidak valid", self.last_text())
        self.assertEqual([], self.provider.created)
        self.assertNotIn(CHAT_ID, self.bot._pending_orders)

    def test_review_is_per_chat(self) -> None:
        self.select_first_product(CHAT_ID)
        self.select_first_product(OTHER_CHAT_ID)
        self.send(CUSTOMER_NO, chat_id=CHAT_ID)

        self.send("081200000001", chat_id=OTHER_CHAT_ID)

        self.assertEqual(
            CUSTOMER_NO, self.bot._pending_orders[CHAT_ID]["customer_no"]
        )
        self.assertEqual(
            "081200000001", self.bot._pending_orders[OTHER_CHAT_ID]["customer_no"]
        )

    def test_pending_review_survives_bot_restart(self) -> None:
        self.select_first_product()
        self.send(CUSTOMER_NO)

        restarted = self.make_bot()
        self.sent.clear()
        restarted.handle_update(
            {
                "callback_query": {
                    "id": "cb-pay",
                    "data": "v1:pay",
                    "message": {"message_id": 92, "chat": {"id": CHAT_ID}},
                }
            }
        )

        self.assertEqual(1, len(self.provider.created))
        self.assertIn("<b>Pesanan Dibuat</b>", self.last_text())

    def test_format_customer_no_keeps_digits_in_groups_of_four(self) -> None:
        self.assertEqual("0812 3455 4320", format_customer_no(CUSTOMER_NO))
        self.assertEqual("1234 5678 9012 3", format_customer_no("1234567890123"))
        self.assertEqual("", format_customer_no(""))

    def test_amend_returns_to_the_page_that_holds_the_product(self) -> None:
        rows = [
            {"buyer_sku_code": f"sku{index:03d}", "product_name": f"Produk {index}",
             "category": "Pulsa", "brand": "TELKOMSEL", "price": 1_000,
             "buyer_product_status": True, "seller_product_status": True}
            for index in range(1, 21)
        ]
        self.provider.results = [rows]
        self.click("/produk")
        self.press("\u203a Berikutnya")
        self.press("Produk 17")
        self.send(CUSTOMER_NO)

        self.press(AMEND)

        callbacks = [str(button["callback_data"]) for button in self.buttons()]
        self.assertIn("v1:page:2", callbacks)

    def test_review_order_text_has_one_rupiah_figure(self) -> None:
        text = review_order_text(
            {"product_name": "Telkomsel 10.000", "sale_price": 12_210}, CUSTOMER_NO
        )

        self.assertEqual(1, text.count("Rp"))
        self.assertIn("Rp 12.210", text)

if __name__ == "__main__":
    unittest.main()
