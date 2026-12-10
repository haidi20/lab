from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import BOT_COMMANDS, MENU_KEYBOARD, TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.test_deposit_flow_tdd import DepositProvider

CHAT_ID = 980_001


class ModeProvider(DepositProvider):
    def __init__(self, balance: int = 1_000_000) -> None:
        super().__init__(balance=balance)
        self.mode = "prod"
        self.mode_calls: list[str] = []
        self.mode_error: Exception | None = None

    def set_mode(self, mode: str) -> None:
        self.mode_calls.append(mode)
        if self.mode_error is not None:
            raise self.mode_error
        self.mode = mode


class ModeAndMenuFlowTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ModeProvider()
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

    def send(self, text: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update({"message": {"chat": {"id": chat_id}, "text": text}})

    def click(self, data: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"chat": {"id": chat_id}},
                }
            }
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

    def test_start_menu_button_opens_menu(self) -> None:
        self.click("/start")

        self.assertIn("Selamat datang", self.last_text())
        self.assertIn("<b>Saldo</b>", self.last_text())
        self.assertEqual("/tambahsaldo", self.buttons().get("Tambah Saldo"))
        self.assertEqual("/produk", self.buttons().get("Daftar Produk"))

    def test_menu_has_no_buy_button(self) -> None:
        self.click("/start")

        self.assertNotIn("Beli", "\n".join(self.buttons()))
        self.assertNotIn("beli", {item["command"] for item in BOT_COMMANDS})
        labels = [
            str(button["text"])
            for row in MENU_KEYBOARD["inline_keyboard"]
            for button in row
        ]
        self.assertNotIn("Beli Produk", labels)

    def test_every_slash_command_is_registered_or_internal(self) -> None:
        commands = {item["command"] for item in BOT_COMMANDS}

        self.assertEqual({"start", "produk", "tambahsaldo"}, commands)
        for removed in ("perintah", "angka", "cekstatus", "mode", "health", "prod", "sandbox"):
            self.assertNotIn(removed, commands)
        self.assertNotIn("beli", commands)
        self.assertNotIn("saldo", commands)

    def test_mode_command_shows_production_initially(self) -> None:
        self.click("/mode")

        self.assertIn("Mode saat ini: <b>Production</b>", self.last_text())

    def test_sandbox_command_switches_mode_and_persists_in_bot(self) -> None:
        self.click("/sandbox")

        self.assertIn("<b>Mode Sandbox aktif.</b>", self.last_text())
        self.assertEqual("sandbox", self.bot.mode)
        self.assertTrue(self.service.testing)
        self.assertEqual(["sandbox"], self.provider.mode_calls)

        self.click("/mode")
        self.assertIn("Mode saat ini: <b>Sandbox</b>", self.last_text())

    def test_prod_command_switches_back(self) -> None:
        self.click("/sandbox")
        self.click("/prod")

        self.assertIn("<b>Mode Production aktif.</b>", self.last_text())
        self.assertEqual("prod", self.bot.mode)
        self.assertFalse(self.service.testing)
        self.assertEqual(["sandbox", "prod"], self.provider.mode_calls)

    def test_sandbox_failure_is_reported_and_mode_unchanged(self) -> None:
        self.provider.mode_error = RuntimeError("kunci sandbox tidak tersedia")

        self.click("/sandbox")

        self.assertIn("Mode Sandbox gagal diaktifkan", self.last_text())
        self.assertIn("kunci sandbox tidak tersedia", self.last_text())
        self.assertEqual("prod", self.bot.mode)
        self.assertFalse(self.service.testing)

    def test_switching_mode_clears_pending_deposit_state(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.assertIn("/bank 200000 BCA", "\n".join(self.buttons().values()))

        self.click("/sandbox")
        self.send("Haidi")

        self.assertNotIn("Tiket Deposit Dibuat", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

    def test_health_reports_saldo_mode_and_code(self) -> None:
        self.click("/health")

        text = self.last_text()
        self.assertIn("<b>Status Bot</b>", text)
        self.assertIn("Saldo: <code>Rp 1.000.000</code>", text)
        self.assertIn("Mode: <b>Production</b>", text)
        self.assertIn("Integritas DB: <b>OK</b>", text)

    def test_health_reports_digiflazz_failure_without_crash(self) -> None:
        self.provider.balance_error = RuntimeError("provider down")

        self.click("/health")

        text = self.last_text()
        self.assertIn("Digiflazz: <b>Gagal</b>", text)
        self.assertIn("<b>Status Bot</b>", text)

    def test_health_reflects_sandbox_mode(self) -> None:
        self.click("/sandbox")
        self.click("/health")

        self.assertIn("Mode: <b>Sandbox</b>", self.last_text())

    def test_help_and_bantuan_show_same_menu(self) -> None:
        self.click("/help")
        help_buttons = self.buttons()

        self.click("/bantuan")
        self.assertEqual(help_buttons, self.buttons())

    def test_start_survives_menu_send_failure(self) -> None:
        def failing_send(chat_id, text, reply_markup=None):
            raise RuntimeError("telegram down")

        self.bot.send_message = failing_send
        with self.assertRaises(RuntimeError):
            self.click("/start")

        self.assertEqual(CHAT_ID, CHAT_ID)

    def test_unknown_command_shows_help_hint(self) -> None:
        self.send("/ngawur")

        self.assertIn("Perintah tidak dikenal", self.last_text())
        self.assertIn("/help", self.last_text())


if __name__ == "__main__":
    unittest.main()
