from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.telegram_store.cli import build_bot_from_env

ENV_KEYS = [
    "TELEGRAM_BOT_TOKEN",
    "DIGIFLAZZ_USERNAME",
    "DIGIFLAZZ_API_KEY",
    "DIGIFLAZZ_DEVELOPMENT_KEY",
    "DIGIFLAZZ_SANDBOX_USERNAME",
    "DIGIFLAZZ_TESTING",
    "DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME",
    "TELEGRAM_STORE_ALLOW_MODE_SWITCH",
]


class SandboxConfigurationTests(unittest.TestCase):
    def build(self, extra: str = "") -> object:
        env_path = Path(tempfile.gettempdir()) / "telegram_store_sandbox_config.env"
        env_path.write_text(
            "TELEGRAM_BOT_TOKEN=token-abc\n"
            "DIGIFLAZZ_USERNAME=production-user\n"
            "DIGIFLAZZ_API_KEY=production-key\n"
            "DIGIFLAZZ_DEVELOPMENT_KEY=development-key\n"
            "DIGIFLAZZ_TESTING=true\n"
            + extra,
            encoding="utf-8",
        )
        self.addCleanup(env_path.unlink, missing_ok=True)
        self.addCleanup(
            patch("modules.telegram_store.bot.load_env_file", lambda path: None).stop
        )
        patch("modules.telegram_store.bot.load_env_file", lambda path: None).start()
        for key in ENV_KEYS:
            os.environ.pop(key, None)
            self.addCleanup(os.environ.pop, key, None)
        with patch("modules.telegram_store.cli.HermesChatClient"):
            return build_bot_from_env(env_path=env_path)

    def test_runtime_sandbox_without_explicit_username_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "DIGIFLAZZ_SANDBOX_USERNAME"):
            self.build()

    def test_runtime_sandbox_uses_explicit_sandbox_username(self) -> None:
        bot = self.build("DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n")
        self.assertEqual("sandbox", bot.mode)
        self.assertEqual("sandbox-user", bot.service.digiflazz.username)
        self.assertEqual("development-key", bot.service.digiflazz.api_key)
        self.assertEqual("development-key", bot.service.digiflazz_api_key)
        self.assertEqual("development-key", bot.service.digiflazz.development_key)
        self.assertNotEqual("production-user", bot.service.digiflazz.username)
        self.assertNotEqual("production-key", bot.service.digiflazz.api_key)

    def test_production_username_override_remains_sandbox(self) -> None:
        bot = self.build(
            "DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME=true\n"
        )
        self.assertEqual("sandbox", bot.mode)
        self.assertEqual("production-user", bot.service.digiflazz.username)
        self.assertEqual("development-key", bot.service.digiflazz.api_key)
        self.assertNotEqual("production-key", bot.service.digiflazz.api_key)

    def test_proxy_url_is_forwarded_to_client(self) -> None:
        bot = self.build(
            "DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n"
            "DIGIFLAZZ_PROXY_URL=http://10.1.2.3:8080\n"
        )

        self.assertEqual("http://10.1.2.3:8080", bot.service.digiflazz.proxy_url)

    def test_sandbox_mode_is_locked_by_default(self) -> None:
        bot = self.build("DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n")

        self.assertTrue(bot.locked_mode)
        self.assertEqual("sandbox", bot.mode)

    def test_locked_sandbox_commands_hide_prod(self) -> None:
        from modules.telegram_store.bot import bot_commands, menu_keyboard

        bot = self.build("DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n")
        commands = [item["command"] for item in bot_commands(bot.locked_mode)]
        callbacks = [
            button["callback_data"]
            for row in menu_keyboard(bot.locked_mode)["inline_keyboard"]
            for button in row
        ]

        self.assertNotIn("prod", commands)
        self.assertNotIn("sandbox", commands)
        self.assertEqual(["start", "produk", "tambahsaldo"], commands)
        self.assertNotIn("/prod", callbacks)
        self.assertNotIn("/sandbox", callbacks)
        self.assertEqual(["/produk", "/tambahsaldo"], callbacks)

    def test_sandbox_lock_can_be_disabled_explicitly(self) -> None:
        bot = self.build(
            "DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n"
            "TELEGRAM_STORE_ALLOW_MODE_SWITCH=true\n"
        )

        self.assertFalse(bot.locked_mode)

if __name__ == "__main__":
    unittest.main()
