from __future__ import annotations

import unittest

from modules.telegram_store.client import ApiError
from modules.telegram_store.diagnose import diagnose

class FakeProvider:
    def __init__(self) -> None:
        self.balance_value = 25_000
        self.balance_error: Exception | None = None
        self.products = [{"buyer_sku_code": "tsel10"}]
        self.price_error: Exception | None = None
        self.deposit_response: dict[str, object] | None = None
        self.deposits: list[tuple[int, str, str]] = []

    def balance(self) -> int:
        if self.balance_error is not None:
            raise self.balance_error
        return self.balance_value

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        if self.price_error is not None:
            raise self.price_error
        return list(self.products)

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.deposits.append((amount, bank, owner_name))
        if self.deposit_response is not None:
            return dict(self.deposit_response)
        return {"rc": "00", "notes": "DEP-DIAG-1"}

class DiagnoseTests(unittest.TestCase):
    def test_all_endpoints_ok(self) -> None:
        report = diagnose(FakeProvider(), egress_ip=lambda: "1.2.3.4")

        statuses = {probe["name"]: probe["status"] for probe in report["probes"]}
        self.assertEqual("ok", statuses["egress-ip"])
        self.assertEqual("ok", statuses["cek-saldo"])
        self.assertEqual("ok", statuses["price-list"])
        self.assertEqual([], report["next_actions"])
        self.assertEqual("1.2.3.4", report["egress_ip"])

    def test_ip_blocker_surfaces_the_exact_ip_and_action(self) -> None:
        provider = FakeProvider()
        provider.balance_error = ApiError(
            "IP Anda tidak kami kenali: 140.213.10.207", error_code=45
        )

        report = diagnose(provider, egress_ip=lambda: "140.213.10.207")

        probe = next(item for item in report["probes"] if item["name"] == "cek-saldo")
        self.assertEqual("blocked", probe["status"])
        self.assertIn("140.213.10.207", probe["detail"])
        self.assertTrue(any("whitelist" in action.lower() for action in report["next_actions"]))
        self.assertTrue(any("140.213.10.207" in action for action in report["next_actions"]))

    def test_signature_blocker_points_to_credentials(self) -> None:
        provider = FakeProvider()
        provider.price_error = ApiError("Signature Anda salah", error_code=41)

        report = diagnose(provider, egress_ip=lambda: "1.2.3.4")

        probe = next(item for item in report["probes"] if item["name"] == "price-list")
        self.assertEqual("blocked", probe["status"])
        self.assertTrue(
            any("kredensial" in action.lower() or "key" in action.lower()
                for action in report["next_actions"])
        )

    def test_deposit_probe_is_opt_in(self) -> None:
        provider = FakeProvider()

        diagnose(provider, egress_ip=lambda: "1.2.3.4")
        self.assertEqual([], provider.deposits)

        report = diagnose(provider, egress_ip=lambda: "1.2.3.4", include_deposit=True)
        self.assertEqual(1, len(provider.deposits))
        self.assertIn("deposit", {item["name"] for item in report["probes"]})

    def test_deposit_ip_rejection_includes_hint(self) -> None:
        provider = FakeProvider()
        provider.deposit_response = {
            "rc": "45",
            "message": "IP Anda tidak kami kenali: 140.213.10.207",
            "ip_whitelist_hint": "Tambahkan IP 140.213.10.207 ke whitelist IP akun Digiflazz.",
        }

        report = diagnose(provider, egress_ip=lambda: "140.213.10.207", include_deposit=True)

        probe = next(item for item in report["probes"] if item["name"] == "deposit")
        self.assertEqual("blocked", probe["status"])
        self.assertIn("whitelist", probe["detail"].lower())

    def test_egress_ip_failure_is_reported_not_raised(self) -> None:
        def explode() -> str:
            raise RuntimeError("offline")

        report = diagnose(FakeProvider(), egress_ip=explode)

        probe = next(item for item in report["probes"] if item["name"] == "egress-ip")
        self.assertEqual("failed", probe["status"])
        self.assertIn("offline", probe["detail"])

    def test_price_list_rate_limit_is_blocked_and_asks_to_wait(self) -> None:
        provider = FakeProvider()
        provider.price_error = ApiError(
            "Anda telah mencapai limitasi pengecekan pricelist, "
            "silahkan coba beberapa saat lagi"
        )

        report = diagnose(provider, egress_ip=lambda: "1.2.3.4")

        probe = next(item for item in report["probes"] if item["name"] == "price-list")
        self.assertEqual("blocked", probe["status"])
        actions = " ".join(report["next_actions"]).lower()
        self.assertIn("tunggu", actions)
        self.assertNotIn("proxy", actions)

if __name__ == "__main__":
    unittest.main()
