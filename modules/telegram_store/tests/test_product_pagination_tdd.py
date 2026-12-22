from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 998_501
PAGE_SIZE = 8

class PagedProvider(ScriptedProvider):
    """Katalog 20 produk supaya paginasi teruji dengan tiga halaman."""

    def __init__(self) -> None:
        super().__init__(
            [[
                product(
                    f"sku{index:02d}",
                    f"Produk Uji {index:02d}.000",
                    price=index * 1_000,
                )
                for index in range(1, 21)
            ]],
            balance=1_000_000,
        )

class ProductPaginationTddTests(unittest.TestCase):
    """Daftar produk dibagi per halaman dan memakai satu gaya navigasi."""

    def setUp(self) -> None:
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=TelegramStoreService(PagedProvider()),
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, markup=None: self.sent.append(
                (chat_id, text, markup)
            ),
            answer_callback_query=lambda query_id: None,
        )

    # --- helpers -----------------------------------------------------
    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def click(self, data: str) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"message_id": 21, "chat": {"id": CHAT_ID}},
                }
            }
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def last_markup(self) -> dict[str, object]:
        return self.sent[-1][2] or {}

    def labels(self) -> list[str]:
        return [
            str(button["text"])
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]

    def callbacks(self) -> list[str]:
        return [
            str(button["callback_data"])
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]

    def press(self, label: str) -> None:
        for row in self.last_markup().get("inline_keyboard", []):
            for button in row:
                if str(button.get("text")) == label:
                    self.click(str(button["callback_data"]))
                    return
        self.fail(f"Tombol {label!r} tidak ada. Tombol: {self.labels()}")

    # --- halaman ------------------------------------------------------
    def test_daftar_produk_menampilkan_halaman_pertama(self) -> None:
        self.send("/produk")

        text = self.last_text()
        self.assertIn("1. <b>Produk Uji 1K</b>", text)
        self.assertIn("8. <b>Produk Uji 8K</b>", text)
        self.assertNotIn("9. <b>Produk Uji 9K</b>", text)
        self.assertIn("1/3", text)
        for label in self.labels():
            self.assertNotIn("Rp", label)

    def test_halaman_berikutnya_berisi_delapan_item_berikutnya(self) -> None:
        self.send("/produk")
        self.press("\u203a Berikutnya")

        text = self.last_text()
        self.assertIn("2/3", text)
        self.assertIn("9. <b>Produk Uji 9K</b>", text)
        self.assertIn("16. <b>Produk Uji 16K</b>", text)
        self.assertNotIn("8. <b>Produk Uji 8K</b>", text)

    def test_halaman_terakhir_tanpa_tombol_berikutnya(self) -> None:
        self.send("/produk")
        self.press("\u203a Berikutnya")
        self.press("\u203a Berikutnya")

        self.assertIn("3/3", self.last_text())
        labels = self.labels()
        self.assertIn("\u2039 Sebelumnya", labels)
        self.assertNotIn("\u203a Berikutnya", labels)
        # Halaman terakhir hanya berisi empat produk (17-20).
        text = self.last_text()
        self.assertIn("17. <b>Produk Uji 17K</b>", text)
        self.assertIn("20. <b>Produk Uji 20K</b>", text)
        self.assertNotIn("21. <b>", text)

    def test_halaman_pertama_tanpa_tombol_sebelumnya(self) -> None:
        self.send("/produk")

        self.assertNotIn("\u2039 Sebelumnya", self.labels())

    def test_tombol_produk_memilih_item_di_halaman_berikutnya(self) -> None:
        self.send("/produk")
        self.press("\u203a Berikutnya")
        self.press("Produk Uji 10K")

        self.assertIn("Produk dipilih", self.last_text())
        self.assertEqual(
            "sku10", self.bot._selected_products[CHAT_ID]["buyer_sku_code"]
        )
        self.assertEqual(0, len(self.bot.service.digiflazz.calls) - 1)

    # --- satu gaya navigasi -------------------------------------------
    def test_daftar_produk_tidak_memakai_reply_keyboard(self) -> None:
        self.send("/produk")

        markup = self.last_markup()
        self.assertIn("inline_keyboard", markup)
        self.assertNotIn("keyboard", markup)

    def test_callback_halaman_memakai_versi_dan_di_bawah_64_byte(self) -> None:
        self.send("/produk")

        for data in self.callbacks():
            self.assertLessEqual(len(data.encode()), 64)
        self.assertIn("v1:page:2", self.callbacks())

class RealCatalogLabelTddTests(unittest.TestCase):
    """A2b: nama 71 produk nyata tidak boleh saling menimpa setelah diringkas."""

    DB = Path(__file__).resolve().parents[1] / "data" / "products.sqlite3"

    def test_label_tombol_semua_produk_nyata_unik(self) -> None:
        if not self.DB.exists():
            self.skipTest("cache produk belum ada")
        connection = sqlite3.connect(self.DB)
        self.addCleanup(connection.close)
        rows = connection.execute("select payload from products").fetchall()
        items = [json.loads(payload) for (payload,) in rows]
        if not items:
            self.skipTest("cache produk kosong")

        from modules.telegram_store.bot import product_button_labels

        labels = product_button_labels(items)
        self.assertEqual(len(items), len(set(labels)), "label tombol ada yang kembar")
        for label in labels:
            self.assertLessEqual(len(label), 24)
            self.assertNotIn("Rp", label)

if __name__ == "__main__":
    unittest.main()
