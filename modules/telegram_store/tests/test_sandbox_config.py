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

if __name__ == "__main__":
    unittest.main()
