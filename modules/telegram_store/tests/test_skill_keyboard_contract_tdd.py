from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 998_101
SKILL_SCRIPTS = Path(".agents/skills/telegram-bot-keyboards-ui/scripts")

def load_validator():
    """Muat validator keyboard resmi dari skill telegram-bot-keyboards-ui."""
    path = SKILL_SCRIPTS / "validate_keyboard.py"
    if not path.exists():
        raise unittest.SkipTest(f"skill validator tidak ditemukan: {path}")
    spec = importlib.util.spec_from_file_location("skill_validate_keyboard", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    if str(SKILL_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SKILL_SCRIPTS))
    spec.loader.exec_module(module)
    return module.validate_inline_keyboard

validate_inline_keyboard = load_validator()

class FlowProvider(ScriptedProvider):
    def __init__(self, balance: int = 1_000_000) -> None:
        super().__init__([[product("tsel10", "Telkomsel 10.000", price=10_000)]], balance=balance)
        self._notes = 0

    def create_deposit(self, amount, bank, owner_name):
        self._notes += 1
        return {
            "rc": "00", "bank": bank, "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678", "amount": amount,
            "notes": f"DEP-SKILL-{self._notes}",
        }

class SkillKeyboardContractTddTests(unittest.TestCase):
    """Kontrak skill: setiap markup di alur top-up valid menurut Bot API."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = FlowProvider()
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token", service=self.service, bot_username="@hn_assistent_bot",
            send_message=lambda c, t, m=None: self.sent.append((c, t, m)),
            answer_callback_query=lambda q: None,
            update_offset_store=self.store, mode="sandbox",
        )
        self.checked: list[str] = []

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def click(self, data: str) -> None:
        self.bot.handle_update({"callback_query": {"id": f"cb-{len(self.sent)}", "data": data,
            "message": {"message_id": 1, "chat": {"id": CHAT_ID}}}})

    def assert_markup_valid(self, stage: str) -> None:
        markup = self.sent[-1][2]
        if markup is None:
            return
        result = validate_inline_keyboard(markup, chat_type="private")
        self.assertEqual([], result["errors"], f"{stage}: {result['errors']}")
        self.checked.append(stage)

    def test_validator_is_real_and_rejects_bad_markup(self) -> None:
        broken = {"inline_keyboard": [[{"text": "X", "callback_data": "x" * 65}]]}
        self.assertTrue(validate_inline_keyboard(broken, chat_type="private")["errors"])

    def test_whole_topup_journey_passes_keyboard_contract(self) -> None:
        self.send("/start")
        self.assert_markup_valid("dashboard")

        self.click("/tambahsaldo")
        self.assert_markup_valid("nominal")

        self.click("/isidaldo 200000")
        self.assert_markup_valid("bank")

        self.click("/bank 200000 Flip")
        self.send("Haidi")
        self.assert_markup_valid("ticket")

        self.click("/ceksaldo DEP-SKILL-1")
        self.assert_markup_valid("pending")

        self.provider.balance_value += 200_000
        self.click("/ceksaldo DEP-SKILL-1")
        self.assert_markup_valid("success")

        self.click("/start")
        self.assert_markup_valid("dashboard-after-topup")
        self.assertIn("Rp 1.200.000", self.sent[-1][1])

        self.assertEqual(
            ["dashboard", "nominal", "bank", "ticket", "pending", "success",
             "dashboard-after-topup"],
            self.checked,
        )

if __name__ == "__main__":
    unittest.main()
