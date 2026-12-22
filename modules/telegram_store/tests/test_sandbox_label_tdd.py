from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import (
    SANDBOX_DESCRIPTION,
    SANDBOX_LABEL,
    SANDBOX_SHORT_DESCRIPTION,
    TelegramStoreBot,
)
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 990_001

class SandboxLabelProvider(ScriptedProvider):
    """Provider deterministik dengan produk, deposit, dan mode switch."""

    def __init__(self, balance: int = 1_000_000) -> None:
        super().__init__([[product("tsel10", "Telkomsel 10.000")]], balance=balance)
        self.deposit_requests: list[tuple[int, str, str]] = []
        self.mode_calls: list[str] = []
        self._notes = 0

    def set_mode(self, mode: str) -> None:
        self.mode_calls.append(mode)

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.deposit_requests.append((amount, bank, owner_name))
        self._notes += 1
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount,
            "notes": f"DEP-LABEL-{self._notes}",
        }

class SandboxLabelTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = SandboxLabelProvider()
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.api_calls: list[tuple[str, dict[str, object]]] = []
        self.bot = self.make_bot()

    def make_bot(self, mode: str = "sandbox") -> TelegramStoreBot:
        return TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
            api_call=lambda method, payload: self.api_calls.append((method, payload)) or {},
            mode=mode,
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def click(self, data: str) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"chat": {"id": CHAT_ID}},
                }
            }
        )

    def last_text(self) -> str:
        return self.sent[-1][1]

    def callbacks(self) -> list[str]:
        markup = self.sent[-1][2] or {}
        return [
            str(button["callback_data"])
            for row in markup.get("inline_keyboard", [])
            for button in row
        ]

    def test_sandbox_mode_labels_start_menu(self) -> None:
        self.send("/start")

        text = self.last_text()
        self.assertTrue(text.startswith(SANDBOX_LABEL), text[:120])
        self.assertIn("MODE SANDBOX", text)
        self.assertIn("Selamat datang", text)

    def test_production_mode_has_no_sandbox_label(self) -> None:
        self.bot = self.make_bot(mode="prod")

        self.send("/start")

        self.assertNotIn("MODE SANDBOX", self.last_text())
        self.assertNotIn("🧪", self.last_text())

    def test_sandbox_label_appears_on_health_and_mode(self) -> None:
        self.click("/health")
        self.assertIn("MODE SANDBOX", self.last_text())
        self.assertIn("Mode: <b>Sandbox</b>", self.last_text())

        self.click("/mode")
        self.assertIn("MODE SANDBOX", self.last_text())
        self.assertIn("Mode saat ini: <b>Sandbox</b>", self.last_text())

    def test_sandbox_label_appears_on_deposit_menu_ticket_and_confirmation(self) -> None:
        self.click("/tambahsaldo")
        self.assertIn("MODE SANDBOX", self.last_text())
        self.assertIn("<b>Tambah Saldo</b>", self.last_text())

        self.click("/isidaldo 200000")
        self.assertIn("MODE SANDBOX", self.last_text())
        self.assertIn("/bank 200000 Flip", self.callbacks())

        self.click("/bank 200000 Flip")
        self.send("Haidi")
        ticket_text = self.last_text()
        self.assertIn("MODE SANDBOX", ticket_text)
        self.assertIn("<b>Tiket Deposit Dibuat</b>", ticket_text)
        ticket_no = ticket_text.split("Berita transfer: <code>", 1)[1].split("</code>", 1)[0]

        self.provider.balance_value += 200_001
        self.click(f"/ceksaldo {ticket_no}")
        confirmation = self.last_text()
        self.assertIn("MODE SANDBOX", confirmation)
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", confirmation)

    def test_sandbox_label_appears_on_order_created(self) -> None:
        self.send("/produk")
        self.click("1")
        self.send("081234554320")
        self.click("v1:pay")

        text = self.last_text()
        self.assertIn("MODE SANDBOX", text)
        self.assertIn("<b>Pesanan Dibuat</b>", text)

    def test_switching_back_to_production_removes_label(self) -> None:
        self.click("/sandbox")
        self.assertIn("MODE SANDBOX", self.last_text())

        self.click("/prod")
        self.assertNotIn("MODE SANDBOX", self.last_text())

        self.send("/start")
        self.assertNotIn("MODE SANDBOX", self.last_text())

    def test_two_argument_send_callback_still_receives_label(self) -> None:
        sent: list[str] = []
        bot = TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
            mode="sandbox",
        )

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertTrue(sent)
        self.assertIn("MODE SANDBOX", sent[-1])

    def test_profile_uses_sandbox_description(self) -> None:
        self.bot.set_bot_profile()

        methods = [method for method, _ in self.api_calls]
        self.assertEqual(["setMyShortDescription", "setMyDescription"], methods)
        short = self.api_calls[0][1]["short_description"]
        description = self.api_calls[1][1]["description"]
        self.assertIn("SANDBOX", str(short))
        self.assertIn("SANDBOX", str(description))
        self.assertLessEqual(len(str(short)), 120)
        self.assertLessEqual(len(str(description)), 512)
        self.assertEqual(SANDBOX_SHORT_DESCRIPTION, short)
        self.assertEqual(SANDBOX_DESCRIPTION, description)

    def test_profile_uses_production_description(self) -> None:
        self.bot = self.make_bot(mode="prod")

        self.bot.set_bot_profile()

        short = self.api_calls[0][1]["short_description"]
        description = self.api_calls[1][1]["description"]
        self.assertNotIn("SANDBOX", str(short))
        self.assertNotIn("SANDBOX", str(description))

    def test_run_sets_profile_and_logs_active_mode(self) -> None:
        self.bot.set_my_commands = lambda: None
        self.bot.get_updates = lambda offset=0: (_ for _ in ()).throw(KeyboardInterrupt())

        with self.assertLogs(level="INFO") as logs:
            self.bot.run()

        self.assertTrue(any("mode=sandbox" in line for line in logs.output), logs.output)
        self.assertEqual(
            ["setMyShortDescription", "setMyDescription"],
            [method for method, _ in self.api_calls],
        )

    def test_profile_failure_does_not_stop_run(self) -> None:
        def failing_api(method: str, payload: dict[str, object]) -> dict[str, object]:
            raise RuntimeError("telegram profile down")

        self.bot.api_call = failing_api
        self.bot.set_my_commands = lambda: None
        self.bot.get_updates = lambda offset=0: (_ for _ in ()).throw(KeyboardInterrupt())

        with self.assertLogs(level="INFO"):
            self.bot.run()

if __name__ == "__main__":
    unittest.main()
