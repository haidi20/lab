from __future__ import annotations

import hashlib
import unittest

from modules.telegram_store import DigiflazzClient


def sign_for(username: str, key: str, salt: str) -> str:
    return hashlib.md5(f"{username}{key}{salt}".encode()).hexdigest()


class RecordingTransport:
    def __init__(self, response: dict[str, object]) -> None:
        self.response = response
        self.calls: list[tuple[str, str, dict[str, object]]] = []

    def __call__(
        self, method: str, url: str, payload: dict[str, object]
    ) -> dict[str, object]:
        self.calls.append((method, url, payload))
        return self.response


class DigiflazzBalanceContractTests(unittest.TestCase):
    def build(self, response: dict[str, object]) -> tuple[DigiflazzClient, RecordingTransport]:
        transport = RecordingTransport(response)
        client = DigiflazzClient(
            username="zowije",
            api_key="production-key",
            transport=transport,
            development_key="development-key",
        )
        return client, transport

    def test_balance_posts_to_cek_saldo_with_deposit_command(self) -> None:
        client, transport = self.build({"data": {"rc": "00", "deposit": 250_000}})

        self.assertEqual(250_000, client.balance())
        method, url, payload = transport.calls[0]
        self.assertEqual("POST", method)
        self.assertEqual("https://api.digiflazz.com/v1/cek-saldo", url)
        self.assertEqual("deposit", payload["cmd"])
        self.assertEqual("zowije", payload["username"])

    def test_balance_signature_uses_depo_salt(self) -> None:
        client, transport = self.build({"data": {"rc": "00", "deposit": 1_000}})

        client.balance()

        self.assertEqual(
            sign_for("zowije", "production-key", "depo"),
            transport.calls[0][2]["sign"],
        )

    def test_balance_signature_uses_development_key_in_sandbox(self) -> None:
        client, transport = self.build({"data": {"deposit": 5_000}})
        client.set_mode("sandbox", allow_production_username=True)

        client.balance()

        self.assertEqual(
            sign_for("zowije", "development-key", "depo"),
            transport.calls[0][2]["sign"],
        )

    def test_balance_returns_to_production_key_after_mode_switch(self) -> None:
        client, transport = self.build({"data": {"rc": "00", "deposit": 7_000}})
        client.set_mode("sandbox", allow_production_username=True)
        client.set_mode("prod")

        client.balance()

        self.assertEqual(
            sign_for("zowije", "production-key", "depo"),
            transport.calls[-1][2]["sign"],
        )

    def test_balance_raises_on_signature_rejection(self) -> None:
        client, _ = self.build({"data": {"rc": "41", "message": "Signature Anda salah"}})

        with self.assertRaises(RuntimeError) as context:
            client.balance()

        self.assertIn("Signature Anda salah", str(context.exception))

    def test_balance_ip_rejection_includes_whitelist_hint(self) -> None:
        client, _ = self.build(
            {"data": {"rc": "45", "message": "IP Anda tidak kami kenali: 1.2.3.4"}}
        )

        with self.assertRaises(RuntimeError) as context:
            client.balance()

        message = str(context.exception)
        self.assertIn("1.2.3.4", message)
        self.assertIn("whitelist", message.lower())

    def test_balance_raises_when_deposit_missing(self) -> None:
        client, _ = self.build({"data": {"rc": "00"}})

        with self.assertRaises(RuntimeError):
            client.balance()


if __name__ == "__main__":
    unittest.main()
