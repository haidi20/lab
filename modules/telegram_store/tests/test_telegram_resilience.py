from __future__ import annotations

import unittest

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.client import ApiError
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.test_telegram_store import FakeDigiflazz


class TelegramResilienceTests(unittest.TestCase):
    def make_bot(self, offset_store=None) -> tuple[TelegramStoreBot, list[str], list[float]]:
        sent: list[str] = []
        sleeps: list[float] = []
        bot = TelegramStoreBot(
            token="token",
            service=TelegramStoreService(FakeDigiflazz()),
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=offset_store,
        )
        bot.set_my_commands = lambda: None
        bot.sleep = lambda seconds: sleeps.append(float(seconds))
        return bot, sent, sleeps

    def run_polls(self, bot: TelegramStoreBot, responses: list[object]) -> None:
        remaining = list(responses)
        calls = 0

        def get_updates(offset: int = 0) -> object:
            nonlocal calls
            calls += 1
            if calls > len(remaining):
                raise KeyboardInterrupt()
            response = remaining[calls - 1]
            if isinstance(response, BaseException):
                raise response
            if isinstance(response, dict) and response.get("ok") is False and "error_code" in response:
                raise ApiError.from_payload(response)
            return response

        bot.get_updates = get_updates  # type: ignore[method-assign]
        bot.run()
        self.assertGreaterEqual(calls, len(remaining))

    def test_rate_limit_retry_uses_retry_after_and_stops_polling_loop(self) -> None:
        bot, _, sleeps = self.make_bot()
        self.run_polls(bot, [{"ok": False, "error_code": 429, "parameters": {"retry_after": 7}}])

        self.assertEqual([7.0], sleeps)

    def test_rate_limit_falls_back_to_exponential_backoff(self) -> None:
        bot, _, sleeps = self.make_bot()
        self.run_polls(bot, [
            {"ok": False, "error_code": 429},
            {"ok": False, "error_code": 429},
        ])

        self.assertEqual([1.0, 2.0], sleeps)

    def test_conflict_error_waits_before_next_poll_and_continues(self) -> None:
        bot, sent, sleeps = self.make_bot()
        self.run_polls(bot, [
            {"ok": False, "error_code": 409, "description": "Conflict: terminated by other getUpdates"},
            [{"update_id": 3, "message": {"chat": {"id": 1}, "text": "/health"}}],
        ])

        self.assertEqual([1.0], sleeps)
        self.assertIn("<b>Status Bot</b>", sent[-1])

    def test_generic_network_timeout_is_retried_with_backoff(self) -> None:
        bot, _, sleeps = self.make_bot()
        self.run_polls(bot, [
            TimeoutError("The read operation timed out"),
            OSError("connection reset"),
        ])

        self.assertEqual([1.0, 2.0], sleeps)

    def test_none_result_is_treated_as_empty_list_and_continues(self) -> None:
        bot, _, sleeps = self.make_bot()
        self.run_polls(bot, [None])

        self.assertEqual([], sleeps)

    def test_http_error_response_payload_is_parsed_for_retry_after(self) -> None:
        import io
        import json
        import urllib.error

        bot, _, _ = self.make_bot()
        payload = {"ok": False, "error_code": 429, "parameters": {"retry_after": 11}, "description": "Too Many Requests"}
        error = urllib.error.HTTPError(
            "https://api.telegram.org/botX/getUpdates",
            429,
            "Too Many Requests",
            {},
            io.BytesIO(json.dumps(payload).encode("utf-8")),
        )
        api_error = bot.telegram_api_error(error)
        self.assertEqual(429, api_error.error_code)
        self.assertEqual(11.0, api_error.retry_after)

    def test_broken_update_does_not_advance_offset_and_next_update_is_processed(self) -> None:
        offsets: list[int] = []

        class StateStore:
            def get_update_offset(self) -> int:
                return 0

            def set_update_offset(self, value: int) -> None:
                offsets.append(value)

        bot, sent, _ = self.make_bot(offset_store=StateStore())
        self.run_polls(bot, [
            [{"update_id": "broken"}],
            [{"update_id": 1, "message": {"chat": {"id": 1}, "text": "/health"}}],
        ])

        self.assertEqual([2], offsets)
        self.assertIn("<b>Status Bot</b>", sent[-1])

    def test_retry_after_is_capped(self) -> None:
        bot, _, sleeps = self.make_bot()
        self.run_polls(bot, [
            {"ok": False, "error_code": 429, "parameters": {"retry_after": 999999}},
        ])

        self.assertEqual([bot.MAX_RETRY_AFTER_SECONDS], sleeps)


if __name__ == "__main__":
    unittest.main()
