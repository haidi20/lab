from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import (
    PRODUCT_PAGE_SIZE,
    TelegramStoreBot,
    product_button_labels,
    start_dashboard_keyboard,
)
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 999_701

def catalog(count: int) -> list[dict[str, object]]:
    return [
        product(f"sku{index:03d}", f"Produk Uji {index:03d}.000", price=index * 1_000)
        for index in range(1, count + 1)
    ]

class DashboardNavigationTddTests(unittest.TestCase):
    """Dashboard hanya menampilkan tiga produk; sisanya lewat daftar lengkap."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider([catalog(12)], balance=1_000_000)
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, markup=None: self.sent.append(
                (chat_id, text, markup)
            ),
            answer_callback_query=lambda query_id: None,
            update_offset_store=self.store,
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def click(self, data: str) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"message_id": 31, "chat": {"id": CHAT_ID}},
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

    def press(self, label: str) -> None:
        for row in self.last_markup().get("inline_keyboard", []):
            for button in row:
                if str(button.get("text")) == label:
                    self.click(str(button["callback_data"]))
                    return
        self.fail(f"Tombol {label!r} tidak ada. Tombol: {self.labels()}")

    def test_dashboard_hanya_tiga_produk(self) -> None:
        self.send("/start")

        text = self.last_text()
        self.assertIn("1. <b>Produk Uji 1K</b>", text)
        self.assertIn("3. <b>Produk Uji 3K</b>", text)
        self.assertNotIn("4. <b>Produk Uji 4K</b>", text)
        self.assertIn("Masih ada 9 produk lain", text)

    def test_dashboard_punya_jalan_ke_seluruh_katalog(self) -> None:
        self.send("/start")

        self.assertIn("Daftar Produk", self.labels())

    def test_lihat_semua_membuka_halaman_pertama_dengan_delapan_item(self) -> None:
        self.send("/start")
        self.press("Daftar Produk")

        text = self.last_text()
        self.assertIn("Halaman 1/2", text)
        self.assertIn("8. <b>Produk Uji 8K</b>", text)
        self.assertNotIn("9. <b>Produk Uji 9K</b>", text)
        self.assertIn(PRODUCT_PAGE_SIZE, (PRODUCT_PAGE_SIZE,))

    def test_label_dashboard_tidak_memuat_rupiah(self) -> None:
        self.send("/start")

        for label in self.labels():
            self.assertNotIn("Rp", label)

    def test_dashboard_tidak_memakai_reply_keyboard(self) -> None:
        self.send("/start")

        self.assertNotIn("keyboard", self.last_markup())
        self.assertIn("inline_keyboard", self.last_markup())

    def test_pilih_produk_dari_dashboard_memberi_jalan_keluar(self) -> None:
        self.send("/start")
        self.press("Produk Uji 2K")

        self.assertIn("Produk dipilih", self.last_text())
        labels = self.labels()
        self.assertTrue(any("Kembali ke daftar" in label for label in labels))
        self.assertTrue(any("Batalkan" in label for label in labels))

    def test_batalkan_pilihan_kembali_ke_dashboard(self) -> None:
        self.send("/start")
        self.press("Produk Uji 2K")
        self.press("Batalkan pilihan")

        self.assertIn("Pilihan dibatalkan", self.last_text())
        self.assertNotIn(CHAT_ID, self.bot._selected_products)

class LabelBuilderTests(unittest.TestCase):
    def test_label_satu_katalog_tetap_unik(self) -> None:
        labels = product_button_labels(catalog(40))

        self.assertEqual(40, len(set(labels)))
        for label in labels:
            self.assertLessEqual(len(label), 24)

class DashboardKeyboardBuilderTests(unittest.TestCase):
    def test_builder_membatasi_tiga_produk(self) -> None:
        markup = start_dashboard_keyboard(catalog(12))
        rows = markup["inline_keyboard"]

        product_buttons = [
            button for row in rows[:-1] for button in row
        ]
        self.assertEqual(3, len(product_buttons))
        first_row_labels = [button["text"] for button in rows[-1]]
        self.assertIn("Daftar Produk", first_row_labels[0])

if __name__ == "__main__":
    unittest.main()
