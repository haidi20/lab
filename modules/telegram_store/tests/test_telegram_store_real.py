from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.bot import load_env_file
from modules.telegram_store.catalog import SQLiteProductCatalog
from modules.telegram_store.client import DigiflazzClient
from modules.telegram_store.service import TelegramStoreService


SANDBOX_HINT = (
    "Kredensial sandbox Digiflazz belum lengkap: isi DIGIFLAZZ_SANDBOX_USERNAME "
    "dan DIGIFLAZZ_DEVELOPMENT_KEY dari dashboard Digiflazz"
)


def sandbox_client(test: unittest.TestCase) -> DigiflazzClient:
    load_env_file(".env")
    if os.environ.get("DIGIFLAZZ_REAL_TESTS", "0") != "1":
        test.skipTest("Real Digiflazz tests require DIGIFLAZZ_REAL_TESTS=1")
    username = os.environ.get("DIGIFLAZZ_SANDBOX_USERNAME", "").strip()
    development_key = os.environ.get("DIGIFLAZZ_DEVELOPMENT_KEY", "").strip()
    if not username or not development_key:
        test.skipTest(SANDBOX_HINT)
    client = DigiflazzClient(
        username,
        development_key,
        development_key=development_key,
        sandbox_username=username,
    )
    client.set_mode("sandbox")
    return client


class TelegramStoreSandboxTests(unittest.TestCase):
    def test_sandbox_mode_never_uses_production_key(self) -> None:
        client = sandbox_client(self)
        self.assertEqual("sandbox", client.mode)
        self.assertEqual(os.environ["DIGIFLAZZ_DEVELOPMENT_KEY"].strip(), client.api_key)
        self.assertEqual(os.environ["DIGIFLAZZ_SANDBOX_USERNAME"].strip(), client.username)
        self.assertNotEqual(os.environ.get("DIGIFLAZZ_API_KEY", "").strip(), client.api_key)

    def test_produk_command_uses_sandbox_products(self) -> None:
        client = sandbox_client(self)
        directory = tempfile.TemporaryDirectory()
        catalog = SQLiteProductCatalog(Path(directory.name) / "products.sqlite3")
        self.addCleanup(catalog.connection.close)
        self.addCleanup(directory.cleanup)
        service = TelegramStoreService(client, markup_percent=10, catalog=catalog)
        sent: list[tuple[int, str, dict[str, object] | None]] = []
        bot = TelegramStoreBot(
            token="test-token",
            service=service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: sent.append((chat_id, text, reply_markup)),
        )

        bot.handle_update({"message": {"chat": {"id": 999001}, "text": "/produk"}})

        text = sent[-1][1]
        if "Daftar produk gagal dimuat" in text and "limitasi" in text.lower():
            self.skipTest(text)
        self.assertIn("<b>Daftar Produk</b>", text)
        markup = sent[-1][2] or {}
        buttons = [button["text"] for row in markup.get("inline_keyboard", []) for button in row]
        self.assertTrue(buttons)
        self.assertTrue(catalog.get_all())
