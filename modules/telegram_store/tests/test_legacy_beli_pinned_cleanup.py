from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.cli import build_bot_from_env
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.test_telegram_store import FakeDigiflazz

CHAT_ID = 970_001


class FakeTelegramApi:
    def __init__(self, pinned: dict[str, object] | None) -> None:
        self.pinned = pinned
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.failures: dict[str, Exception] = {}

    def __call__(self, method: str, payload: dict[str, object]) -> dict[str, object]:
        self.calls.append((method, payload))
        if method in self.failures:
            raise self.failures[method]
        if method == "getChat":
            return {"ok": True, "result": {"id": CHAT_ID, "pinned_message": self.pinned}}
        return {"ok": True, "result": True}

    def methods(self) -> list[str]:
        return [method for method, _ in self.calls]


def build_bot(api: FakeTelegramApi, *, enabled: bool = True) -> TelegramStoreBot:
    return TelegramStoreBot(
        token="token",
        service=TelegramStoreService(FakeDigiflazz()),
        bot_username="@hn_assistent_bot",
        send_message=lambda chat_id, text, reply_markup=None: None,
        answer_callback_query=lambda callback_query_id: None,
        api_call=api,
        cleanup_legacy_pinned=enabled,
    )


class LegacyBeliPinnedCleanupTests(unittest.TestCase):
    def test_old_beli_pinned_message_is_deleted_and_unpinned(self) -> None:
        api = FakeTelegramApi({"message_id": 42, "text": "Format: /beli <SKU> <nomor/id tujuan>"})
        bot = build_bot(api)

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertIn("deleteMessage", api.methods())
        self.assertIn("unpinChatMessage", api.methods())
        delete = [payload for method, payload in api.calls if method == "deleteMessage"][0]
        self.assertEqual(42, delete["message_id"])
        self.assertEqual(CHAT_ID, delete["chat_id"])

    def test_current_menu_pinned_message_is_left_alone(self) -> None:
        api = FakeTelegramApi({"message_id": 7, "text": "Selamat datang di @hn_assistent_bot. Silakan pilih menu:"})
        bot = build_bot(api)

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertEqual(["getChat"], api.methods())

    def test_chat_without_pinned_message_is_left_alone(self) -> None:
        api = FakeTelegramApi(None)
        bot = build_bot(api)

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertEqual(["getChat"], api.methods())

    def test_cleanup_runs_once_per_chat(self) -> None:
        api = FakeTelegramApi({"message_id": 42, "text": "Format: /beli TSEL10 08123"})
        bot = build_bot(api)

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})
        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/cekstatus"}})

        self.assertEqual(1, api.methods().count("getChat"))

    def test_cleanup_is_skipped_when_disabled(self) -> None:
        api = FakeTelegramApi({"message_id": 42, "text": "Format: /beli TSEL10 08123"})
        bot = build_bot(api, enabled=False)

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertEqual([], api.calls)

    def test_cleanup_failure_does_not_break_the_reply(self) -> None:
        sent: list[str] = []
        api = FakeTelegramApi({"message_id": 42, "text": "Format: /beli TSEL10 08123"})
        api.failures["getChat"] = RuntimeError("telegram down")
        bot = TelegramStoreBot(
            token="token",
            service=TelegramStoreService(FakeDigiflazz()),
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
            api_call=api,
            cleanup_legacy_pinned=True,
        )

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertTrue(sent)
        self.assertIn("Silakan pilih menu", sent[-1])

    def test_delete_failure_still_unpins(self) -> None:
        api = FakeTelegramApi({"message_id": 42, "text": "Format: /beli TSEL10 08123"})
        api.failures["deleteMessage"] = RuntimeError("message too old")
        bot = build_bot(api)

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertIn("unpinChatMessage", api.methods())


    def test_old_beli_pin_behind_other_text_is_still_cleaned(self) -> None:
        api = FakeTelegramApi(
            {
                "message_id": 42,
                "text": "Menu lama bot\n\nFormat: /beli <SKU> <nomor/id tujuan>",
            }
        )
        bot = build_bot(api)

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})

        self.assertIn("deleteMessage", api.methods())
        self.assertIn("unpinChatMessage", api.methods())

    def test_build_bot_from_env_enables_legacy_pin_cleanup(self) -> None:
        env_path = Path(tempfile.gettempdir()) / "telegram_store_legacy_pin.env"
        env_path.write_text("TELEGRAM_BOT_TOKEN=token-abc\n", encoding="utf-8")
        env_keys = ["TELEGRAM_BOT_TOKEN", "DIGIFLAZZ_USERNAME", "DIGIFLAZZ_API_KEY"]
        saved = {key: os.environ.pop(key, None) for key in env_keys}
        try:
            bot = build_bot_from_env(env_path=env_path)
            self.assertTrue(bot.cleanup_legacy_pinned_enabled)
        finally:
            env_path.unlink(missing_ok=True)
            for key, value in saved.items():
                if value is not None:
                    os.environ[key] = value

    def test_pinned_menu_with_beli_button_is_removed(self) -> None:
        api = FakeTelegramApi(
            {
                "message_id": 43,
                "text": "Selamat datang di @hn_assistent_bot. Silakan pilih menu:",
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {"text": "Lihat Produk", "callback_data": "/produk"},
                            {"text": "Beli Produk", "callback_data": "/beli"},
                        ]
                    ]
                },
            }
        )
        bot = build_bot(api)
        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})
        self.assertIn("deleteMessage", api.methods())
        self.assertIn("unpinChatMessage", api.methods())
        delete = [payload for method, payload in api.calls if method == "deleteMessage"][0]
        self.assertEqual(43, delete["message_id"])

    def test_beli_callback_without_label_is_still_removed(self) -> None:
        api = FakeTelegramApi(
            {
                "message_id": 44,
                "text": "Menu toko",
                "reply_markup": {
                    "inline_keyboard": [[{"text": "tombol", "callback_data": "/beli"}]]
                },
            }
        )
        bot = build_bot(api)
        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})
        self.assertIn("deleteMessage", api.methods())

    def test_pinned_current_menu_without_beli_is_left_alone(self) -> None:
        api = FakeTelegramApi(
            {
                "message_id": 45,
                "text": "Selamat datang di @hn_assistent_bot. Silakan pilih menu:",
                "reply_markup": {
                    "inline_keyboard": [
                        [{"text": "Daftar Produk", "callback_data": "/produk"}],
                        [{"text": "Tambah Saldo", "callback_data": "/tambahsaldo"}],
                    ]
                },
            }
        )
        bot = build_bot(api)
        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/start"}})
        self.assertEqual(["getChat"], api.methods())


if __name__ == "__main__":
    unittest.main()
