from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.telegram_store import runtime
from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product


def make_bot(sent: list[str]) -> TelegramStoreBot:
    service = TelegramStoreService(ScriptedProvider([[product('tsel10', 'Telkomsel 10.000')]]))
    service.digiflazz.balance_value = 1_250_000
    return TelegramStoreBot(
        token='secret-telegram-token',
        service=service,
        send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
        answer_callback_query=lambda callback_query_id: None,
    )


class CodeStalenessUnitTests(unittest.TestCase):
    def test_fresh_code_is_not_stale(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'bot.py'
            source.write_text('VERSION = 1', encoding='utf-8')
            loaded = runtime.code_fingerprint(source)
            self.assertFalse(runtime.code_stale(source, loaded))

    def test_changed_code_is_stale(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'bot.py'
            source.write_text('VERSION = 1', encoding='utf-8')
            loaded = runtime.code_fingerprint(source)
            source.write_text('VERSION = 2', encoding='utf-8')
            self.assertTrue(runtime.code_stale(source, loaded))

    def test_missing_file_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / 'bot.py'
            self.assertFalse(runtime.code_stale(missing, 'abc'))

    def test_loaded_fingerprint_is_captured_at_import(self) -> None:
        self.assertEqual(runtime.code_fingerprint(), runtime.LOADED_FINGERPRINT)

    def test_fingerprint_of_directory_covers_every_source_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory)
            (package / 'bot.py').write_text('VERSION = 1', encoding='utf-8')
            (package / 'client.py').write_text('KEY = "a"', encoding='utf-8')
            loaded = runtime.code_fingerprint(package)
            self.assertFalse(runtime.code_stale(package, loaded))

    def test_change_in_non_bot_module_is_detected_as_stale(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory)
            (package / 'bot.py').write_text('VERSION = 1', encoding='utf-8')
            (package / 'client.py').write_text('KEY = "a"', encoding='utf-8')
            loaded = runtime.code_fingerprint(package)
            (package / 'client.py').write_text('KEY = "b"', encoding='utf-8')
            self.assertTrue(runtime.code_stale(package, loaded))

    def test_default_fingerprint_covers_every_package_source(self) -> None:
        package = runtime.BOT_MODULE_PATH.parent
        self.assertTrue(any(path.name == 'client.py' for path in package.glob('*.py')))
        self.assertNotEqual(
            runtime.code_fingerprint(),
            hashlib.sha256(runtime.BOT_MODULE_PATH.read_bytes()).hexdigest()[:12],
        )


class HealthStalenessTests(unittest.TestCase):
    def test_health_reports_latest_code(self) -> None:
        sent: list[str] = []
        bot = make_bot(sent)
        with patch('modules.telegram_store.bot.code_stale', return_value=False):
            bot.handle_update({'message': {'chat': {'id': 77}, 'text': '/health'}})
        self.assertIn('Kode: <b>Terbaru</b>', sent[-1])
        self.assertNotIn('Belum di-restart', sent[-1])

    def test_health_warns_when_running_code_is_outdated(self) -> None:
        sent: list[str] = []
        bot = make_bot(sent)
        with patch('modules.telegram_store.bot.code_stale', return_value=True):
            bot.handle_update({'message': {'chat': {'id': 77}, 'text': '/health'}})
        self.assertIn('Kode: <b>Belum di-restart</b>', sent[-1])


if __name__ == "__main__":
    unittest.main()
