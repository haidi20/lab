from __future__ import annotations

import unittest

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.test_deposit_flow_tdd import DepositProvider

CHAT_ID = 975_001


class DepositProviderErrorTests(unittest.TestCase):
    """A rejected deposit must answer the user, never break the handler."""

    def setUp(self) -> None:
        self.provider = DepositProvider()
        self.service = TelegramStoreService(self.provider)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
        )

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

    def send(self, text: str) -> None:
        self.bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": text}})

    def start_deposit(self) -> None:
        self.click("/isidaldo 200000")
        self.click("/bank 200000 Flip")

    def test_provider_rejection_is_shown_to_the_user(self) -> None:
        self.provider.deposit_response = {
            "rc": "45",
            "message": "IP Anda tidak kami kenali",
        }
        self.start_deposit()

        self.send("Pemilik Rekening")

        self.assertIn("Deposit gagal", self.sent[-1][1])
        self.assertIn("IP Anda tidak kami kenali", self.sent[-1][1])

    def test_provider_exception_is_shown_to_the_user(self) -> None:
        def explode(amount: int, bank: str, owner_name: str) -> dict[str, object]:
            raise RuntimeError("Koneksi Digiflazz gagal: timeout")

        self.provider.create_deposit = explode  # type: ignore[assignment]
        self.start_deposit()

        self.send("Pemilik Rekening")

        self.assertIn("Deposit gagal", self.sent[-1][1])
        self.assertIn("timeout", self.sent[-1][1])

    def test_failed_deposit_clears_pending_bank_state(self) -> None:
        self.provider.deposit_response = {"rc": "45", "message": "ditolak"}
        self.start_deposit()
        self.send("Pemilik Rekening")
        requests_after_failure = len(self.provider.deposit_requests)

        self.send("Pemilik Rekening")

        self.assertEqual(requests_after_failure, len(self.provider.deposit_requests))
        self.assertNotIn("Tiket Deposit Dibuat", self.sent[-1][1])

    def test_ip_whitelist_hint_reaches_the_user(self) -> None:
        self.provider.deposit_response = {
            "rc": "45",
            "message": "IP Anda tidak kami kenali: 140.213.10.207",
            "ip_whitelist_hint": (
                "Tambahkan IP 140.213.10.207 ke whitelist IP akun Digiflazz."
            ),
        }
        self.start_deposit()

        self.send("Pemilik Rekening")

        text = self.sent[-1][1]
        self.assertIn("140.213.10.207", text)
        self.assertIn("whitelist", text.lower())

    def test_ip_failure_does_not_suggest_retrying_later(self) -> None:
        self.provider.deposit_response = {
            "rc": "45",
            "message": "IP Anda tidak kami kenali: 140.213.10.207",
            "ip_whitelist_hint": (
                "Tambahkan IP 140.213.10.207 ke whitelist IP akun Digiflazz."
            ),
        }
        self.start_deposit()

        self.send("Pemilik Rekening")

        text = self.sent[-1][1]
        self.assertIn("whitelist", text.lower())
        # "beberapa saat lagi" menyesatkan: masalahnya bukan gangguan sementara.
        self.assertNotIn("beberapa saat lagi", text.lower())

    def test_retry_after_failure_creates_a_new_ticket(self) -> None:
        self.provider.deposit_response = {"rc": "45", "message": "ditolak"}
        self.start_deposit()
        self.send("Pemilik Rekening")
        self.provider.deposit_response = None

        self.start_deposit()
        self.send("Pemilik Rekening")

        self.assertIn("Tiket Deposit Dibuat", self.sent[-1][1])


if __name__ == "__main__":
    unittest.main()
