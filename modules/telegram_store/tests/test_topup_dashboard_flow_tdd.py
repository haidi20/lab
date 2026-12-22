from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import SANDBOX_LABEL, TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 997_001
CUSTOMER = "081234554320"

class TopUpProvider(ScriptedProvider):
    """Provider sandbox deterministik: saldo bertambah hanya saat 'transfer'."""

    def __init__(self, balance: int = 1_000_000) -> None:
        super().__init__(
            [[product("tsel10", "Telkomsel 10.000", price=10_000)]],
            balance=balance,
        )
        self.deposits: list[tuple[int, str, str]] = []
        self._notes = 0

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.deposits.append((amount, bank, owner_name))
        self._notes += 1
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount,
            "notes": f"DEP-TOPUP-{self._notes}",
        }

class TopUpDashboardFlowTddTests(unittest.TestCase):
    """Simulasi penuh: /start -> Tambah Saldo -> tiket -> saldo masuk -> info saldo."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = TopUpProvider()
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
            mode="sandbox",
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
                    "message": {"message_id": 11, "chat": {"id": CHAT_ID}},
                }
            }
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def last_markup(self) -> dict[str, object]:
        return self.sent[-1][2] or {}

    def callbacks(self) -> list[str]:
        return [
            str(button["callback_data"])
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]

    def labels(self) -> list[str]:
        return [
            str(button["text"])
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]

    def press(self, label: str) -> None:
        """Tekan tombol berdasarkan label yang benar-benar tampil di chat."""
        markup = self.last_markup()
        for row in markup.get("inline_keyboard", []):
            for button in row:
                if str(button.get("text")) == label:
                    self.click(str(button["callback_data"]))
                    return
        self.fail(f"Tombol {label!r} tidak ada. Tombol: {self.labels()}")

    def dashboard_balance(self) -> str:
        text = self.last_text()
        self.assertIn("<b>Saldo</b>", text)
        section = text.split("<b>Saldo</b>", 1)[1].split("<b>Pilih Produk</b>", 1)[0]
        return section.strip()

    def ticket_no(self) -> str:
        text = self.last_text()
        return text.split("Berita transfer: <code>", 1)[1].split("</code>", 1)[0]

    # --- skenario ----------------------------------------------------
    def test_topup_from_start_until_balance_info_updates(self) -> None:
        # 1. /start menampilkan saldo awal dan produk di bawahnya.
        self.send("/start")
        self.assertTrue(self.last_text().startswith(SANDBOX_LABEL))
        self.assertIn("Rp 1.000.000", self.dashboard_balance())
        self.assertIn("Telkomsel 10K", self.last_text())
        self.assertLess(
            self.last_text().index("<b>Saldo</b>"),
            self.last_text().index("<b>Pilih Produk</b>"),
        )

        # 2. Tekan tombol Tambah Saldo dari dashboard.
        self.press("Tambah Saldo")
        self.assertIn("<b>Tambah Saldo</b>", self.last_text())
        self.assertIn("Saldo saat ini: <code>Rp 1.000.000</code>", self.last_text())

        # 3. Pilih nominal dari tombol yang tampil.
        self.press("Rp 200.000")
        self.assertIn("<b>Pilih Bank</b>", self.last_text())

        # 4. Pilih bank sandbox dari tombol.
        self.press("Flip")
        self.assertIn("Kirim nama pemilik rekening.", self.last_text())

        # 5. Kirim nama pemilik -> tiket deposit + tombol cek saldo masuk.
        self.send("Haidi")
        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())
        self.assertIn("Cek Saldo Masuk", self.labels())
        ticket_no = self.ticket_no()
        self.assertEqual(
            "Pending", self.store.find_deposit(ticket_no)["status"]
        )
        self.assertEqual([(200_000, "Flip", "Haidi")], self.provider.deposits)

        # 6. Cek sebelum dana masuk -> tetap pending, saldo belum berubah.
        self.press("Cek Saldo Masuk")
        self.assertIn("<b>Saldo Belum Masuk</b>", self.last_text())
        self.assertIn("Saldo saat ini: <code>Rp 1.000.000</code>", self.last_text())

        # 7. Simulasikan dana sandbox masuk.
        self.provider.balance_value += 200_000

        # 8. Cek lagi -> konfirmasi sukses + info saldo baru.
        self.press("Cek Saldo Masuk")
        confirmation = self.last_text()
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", confirmation)
        self.assertIn("Nominal: <code>Rp 200.000</code>", confirmation)
        self.assertIn("Saldo sekarang: <code>Rp 1.200.000</code>", confirmation)
        ticket = self.store.find_deposit(ticket_no)
        self.assertEqual("Sukses", ticket["status"])
        self.assertEqual(1_200_000, ticket["balance_after"])

        # 9. Buka /start lagi -> bagian info Saldo menampilkan saldo terbaru.
        self.send("/start")
        self.assertIn("Rp 1.200.000", self.dashboard_balance())
        self.assertIn("<b>Pilih Produk</b>", self.last_text())

    def test_tambahsaldo_menu_shows_latest_balance_after_topup(self) -> None:
        self.send("/start")
        self.press("Tambah Saldo")
        self.press("Rp 200.000")
        self.press("Flip")
        self.send("Haidi")
        ticket_no = self.ticket_no()
        self.provider.balance_value += 200_000
        self.click(f"/ceksaldo {ticket_no}")
        self.assertIn("Rp 1.200.000", self.last_text())

        self.send("/tambahsaldo")

        self.assertIn("Saldo saat ini: <code>Rp 1.200.000</code>", self.last_text())

    def test_status_info_shows_credited_balance_after_topup(self) -> None:
        """Info user lewat /status juga harus memuat saldo hasil top-up."""
        self.send("/start")
        self.press("Tambah Saldo")
        self.press("Rp 200.000")
        self.press("Flip")
        self.send("Haidi")
        ticket_no = self.ticket_no()
        self.provider.balance_value += 200_000
        self.click(f"/ceksaldo {ticket_no}")
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())

        self.send("/status")

        self.assertIn("Saldo: <code>Rp 1.200.000</code>", self.last_text())

    def test_purchase_after_topup_uses_the_credited_balance(self) -> None:
        self.send("/start")
        self.press("Tambah Saldo")
        self.press("Rp 200.000")
        self.press("Flip")
        self.send("Haidi")
        ticket_no = self.ticket_no()
        self.provider.balance_value += 200_000
        self.click(f"/ceksaldo {ticket_no}")

        self.send("/start")
        self.press("Telkomsel 10K")
        self.send(CUSTOMER)
        self.click("v1:pay")

        self.assertIn("<b>Pesanan Dibuat</b>", self.last_text())
        self.assertEqual(1, len(self.provider.created))

if __name__ == "__main__":
    unittest.main()
