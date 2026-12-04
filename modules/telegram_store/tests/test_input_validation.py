from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product


class InputValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)

    def provider(self) -> ScriptedProvider:
        return ScriptedProvider([[
            product("tsel10", "Telkomsel 10.000"),
            product("pln50", "Token PLN 50", category="PLN", brand="PLN"),
            product("pdam", "PDAM", category="PDAM"),
            product("bpjs", "BPJS", category="BPJS"),
            product("game", "Mobile Legends 86", category="Games"),
            product("internet", "Internet", category="Internet"),
            product("tv", "TV Kabel", category="TV"),
            product("emoney", "E-Money", category="E-Money"),
        ]])

    def service(self, provider: ScriptedProvider | None = None) -> TelegramStoreService:
        return TelegramStoreService(provider or self.provider(), orders=self.store)

    def bot(self, service: TelegramStoreService) -> tuple[TelegramStoreBot, list[str]]:
        sent: list[str] = []
        bot = TelegramStoreBot(
            token="token",
            service=service,
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
        )
        return bot, sent

    def test_pulsa_requires_indonesian_mobile_format(self) -> None:
        service = self.service()
        for number in ("abc", "08", "0812", "1234567890", "6281234567890", "0812-3456-7890"):
            with self.subTest(number=number):
                with self.assertRaisesRegex(ValueError, "nomor HP"):
                    service.order("tsel10", number)
        self.assertEqual([], service.digiflazz.created)

    def test_each_category_gets_its_own_customer_number_rules(self) -> None:
        service = self.service()
        cases: list[tuple[str, list[str], str]] = [
            ("pln50", ["", "530000000001a", "5" * 40], "530000000001"),
            ("pdam", ["", "12ab", "1" * 40], "1013226"),
            ("bpjs", ["123", "12ab", "8" * 9], "8801234560001"),
            ("game", ["", "abc", "12"], "1234567890"),
            ("internet", ["", "abc", "12"], "6391601001"),
            ("tv", ["", "abc", "12"], "127246500101"),
            ("emoney", ["", "abc", "123"], "082100000001"),
        ]
        for sku, invalid_values, valid_value in cases:
            with self.subTest(sku=sku):
                for invalid in invalid_values:
                    with self.assertRaisesRegex(ValueError, "nomor tujuan"):
                        service.order(sku, invalid)
                order = service.order(sku, valid_value)
                self.assertEqual(valid_value, order["customer_no"])

    def test_overlong_customer_number_is_rejected_before_provider_call(self) -> None:
        service = self.service()
        with self.assertRaisesRegex(ValueError, "nomor HP"):
            service.order("tsel10", "0" * 40)
        self.assertEqual([], service.digiflazz.created)

    def test_extra_arguments_are_rejected_explicitly(self) -> None:
        service = self.service()
        bot, sent = self.bot(service)
        bot.handle_update({"message": {"chat": {"id": 1}, "text": "/beli tsel10 081234567890 999"}})
        self.assertIn("Format: /beli", sent[-1])
        self.assertEqual([], service.digiflazz.created)

    def test_bank_command_without_amount_answers_instead_of_crashing(self) -> None:
        bot, sent = self.bot(self.service())
        for text in ("/bank", "/bank abc BCA", "/isidaldo abc"):
            with self.subTest(text=text):
                bot.handle_update({"message": {"chat": {"id": 2}, "text": text}})
                self.assertIn("Minimal deposit", sent[-1])

    def test_negative_or_text_deposit_amount_is_rejected(self) -> None:
        bot, sent = self.bot(self.service())
        for text in ("/isidaldo -1000", "/isidaldo oops", "/isidaldo 0"):
            with self.subTest(text=text):
                bot.handle_update({"message": {"chat": {"id": 3}, "text": text}})
                self.assertIn("Minimal deposit", sent[-1])
        self.assertNotIn(3, bot._deposit_amounts)
        self.assertNotIn(3, bot._deposit_banks)


if __name__ == "__main__":
    unittest.main()
