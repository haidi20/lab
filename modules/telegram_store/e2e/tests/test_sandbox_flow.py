from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.telegram_store.client import ApiError
from modules.telegram_store.e2e.sandbox_flow import (
    SandboxConfig,
    preflight,
    run_sandbox_flow,
)


def product(sku: str = "s10", category: str = "Pulsa") -> dict[str, object]:
    return {
        "buyer_sku_code": sku,
        "product_name": "Telkomsel 10.000",
        "category": category,
        "brand": "TELKOMSEL",
        "seller_name": "Digiflazz",
        "price": 10_000,
        "buyer_product_status": True,
        "seller_product_status": True,
    }


class HarnessProvider:
    def __init__(self) -> None:
        self.balance_value = 0
        self.balance_error: Exception | None = None
        self.products = [product()]
        self.price_error: Exception | None = None
        self.deposit_error: Exception | None = None
        self.deposit_response: dict[str, object] | None = None
        self.order_response: dict[str, object] | None = None
        self.status_response: dict[str, object] | None = None
        self.created: list[dict[str, object]] = []
        self.deposits: list[tuple[int, str, str]] = []

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def balance(self) -> int:
        if self.balance_error is not None:
            raise self.balance_error
        return self.balance_value

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        if self.price_error is not None:
            raise self.price_error
        items = [dict(item) for item in self.products]
        if code:
            items = [item for item in items if item.get("buyer_sku_code") == code]
        return items

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.deposits.append((amount, bank, owner_name))
        if self.deposit_error is not None:
            raise self.deposit_error
        if self.deposit_response is not None:
            return dict(self.deposit_response)
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount,
            "notes": "DEP-HARNESS-1",
        }

    def create_transaction(
        self,
        buyer_sku_code: str,
        customer_no: str,
        ref_id: str,
        testing: bool = False,
    ) -> dict[str, object]:
        self.created.append(
            {
                "sku": buyer_sku_code,
                "customer_no": customer_no,
                "ref_id": ref_id,
                "testing": testing,
            }
        )
        if self.order_response is not None:
            return dict(self.order_response)
        return {"price": 10_000, "status": "Pending", "message": "Pesanan diterima"}

    def transaction_status(
        self,
        buyer_sku_code: str,
        customer_no: str,
        ref_id: str,
    ) -> dict[str, object]:
        return dict(self.status_response or {"status": "Pending", "message": "Menunggu"})


class SandboxFlowTests(unittest.TestCase):
    def write_env(self, extra: str = "") -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / ".env"
        path.write_text(
            "TELEGRAM_BOT_TOKEN=telegram-secret\n"
            "DIGIFLAZZ_USERNAME=production-user\n"
            "DIGIFLAZZ_API_KEY=production-secret\n"
            "DIGIFLAZZ_DEVELOPMENT_KEY=development-secret\n"
            + extra,
            encoding="utf-8",
        )
        return path

    def run_with(self, provider: HarnessProvider, scenario: str):
        config = SandboxConfig(
            telegram_token="telegram-secret",
            username="production-user",
            api_key="production-secret",
            development_key="development-secret",
            sandbox_username="sandbox-user",
        )
        return run_sandbox_flow(
            config,
            provider=provider,
            scenarios=[scenario],
        )

    def test_preflight_rejects_missing_sandbox_username(self) -> None:
        # Isolate from the developer's real .env so the assertion stays about
        # a config that truly has no sandbox username and no override.
        with patch.dict(
            os.environ,
            {
                "DIGIFLAZZ_SANDBOX_USERNAME": "",
                "DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME": "",
            },
        ):
            config = SandboxConfig.from_env(self.write_env())

        result = preflight(config)

        self.assertFalse(result.ready)
        self.assertTrue(
            any("DIGIFLAZZ_SANDBOX_USERNAME" in blocker for blocker in result.blockers)
        )

    def test_config_reads_proxy_url_from_env_file(self) -> None:
        config = SandboxConfig.from_env(
            self.write_env(
                "DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n"
                "DIGIFLAZZ_PROXY_URL=http://10.9.9.9:8080\n"
            )
        )

        self.assertEqual("http://10.9.9.9:8080", config.proxy_url)

    def test_config_proxy_defaults_to_empty(self) -> None:
        config = SandboxConfig.from_env(self.write_env("DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n"))

        self.assertEqual("", config.proxy_url)

    def test_preflight_accepts_complete_config_and_hides_secrets(self) -> None:
        config = SandboxConfig.from_env(
            self.write_env("DIGIFLAZZ_SANDBOX_USERNAME=sandbox-user\n")
        )

        result = preflight(config)

        self.assertTrue(result.ready)
        self.assertNotIn("production-secret", str(config))
        self.assertNotIn("development-secret", str(config))
        self.assertNotIn("production-secret", str(result))

    def test_menu_scenario_has_no_beli_and_shows_balance(self) -> None:
        provider = HarnessProvider()
        provider.balance_value = 125_000

        report = self.run_with(provider, "menu")

        self.assertEqual("ok", report.results[0].status, report.results[0].detail)
        self.assertNotIn("Beli", " ".join(report.results[0].steps))

    def test_deposit_provider_ip_rejection_is_blocked(self) -> None:
        provider = HarnessProvider()
        provider.deposit_error = ApiError("IP Anda tidak kami kenali", error_code=45)

        report = self.run_with(provider, "deposit")

        self.assertEqual("blocked", report.results[0].status)
        self.assertIn("IP", report.results[0].detail)
        self.assertNotIn("development-secret", str(report.to_dict()))

    def test_ip_rejection_detail_includes_whitelist_action(self) -> None:
        provider = HarnessProvider()
        provider.deposit_error = ApiError(
            "IP Anda tidak kami kenali: 140.213.10.207", error_code=45
        )

        report = self.run_with(provider, "deposit")

        detail = report.results[0].detail
        self.assertIn("140.213.10.207", detail)
        self.assertIn("whitelist", detail.lower())

    def test_deposit_flow_reaches_ticket_and_pending_check(self) -> None:
        provider = HarnessProvider()

        report = self.run_with(provider, "deposit")

        self.assertEqual("ok", report.results[0].status, report.results[0].detail)
        self.assertEqual([(200_000, "Flip", "Haidi")], provider.deposits)

    def test_purchase_flow_reaches_status(self) -> None:
        provider = HarnessProvider()
        provider.status_response = {"status": "Sukses", "message": "Transaksi berhasil"}

        report = self.run_with(provider, "purchase")

        self.assertEqual("ok", report.results[0].status, report.results[0].detail)
        self.assertEqual(1, len(provider.created))
        self.assertTrue(provider.created[0]["testing"])

    def test_pricelist_signature_error_is_blocked(self) -> None:
        provider = HarnessProvider()
        provider.price_error = ApiError("Signature Anda salah", error_code=41)

        report = self.run_with(provider, "purchase")

        self.assertEqual("blocked", report.results[0].status)
        self.assertIn("Kredensial", report.results[0].detail)

    def test_mode_scenario_switches_to_sandbox(self) -> None:
        provider = HarnessProvider()

        report = self.run_with(provider, "mode")

        self.assertEqual("ok", report.results[0].status, report.results[0].detail)
        self.assertEqual("sandbox", provider.mode)

    def test_sequential_scenarios_do_not_share_update_dedupe(self) -> None:
        provider = HarnessProvider()
        config = SandboxConfig(
            telegram_token="telegram-secret",
            username="production-user",
            api_key="production-secret",
            development_key="development-secret",
            sandbox_username="sandbox-user",
        )

        report = run_sandbox_flow(
            config,
            provider=provider,
            scenarios=["menu", "mode"],
        )

        self.assertEqual(["ok", "ok"], [item.status for item in report.results])

    def test_production_username_override_is_reported_as_ready(self) -> None:
        config = SandboxConfig.from_env(
            self.write_env("DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME=true\n")
        )

        result = preflight(config)

        self.assertTrue(result.ready)
        self.assertTrue(config.allow_production_username)

    def test_http_failure_is_classified_as_blocked(self) -> None:
        provider = HarnessProvider()
        provider.deposit_error = OSError("koneksi ditolak")

        report = self.run_with(provider, "deposit")

        self.assertEqual("blocked", report.results[0].status)

    def test_harness_redacts_secret_values_from_provider_errors(self) -> None:
        provider = HarnessProvider()
        provider.deposit_error = RuntimeError("token development-secret ditolak")

        report = self.run_with(provider, "deposit")

        payload = str(report.to_dict())
        self.assertNotIn("development-secret", payload)
        self.assertIn("[REDACTED]", payload)

    def test_report_redacts_credentials_echoed_into_chat(self) -> None:
        provider = HarnessProvider()
        provider.price_error = RuntimeError("production-secret development-secret")

        report = self.run_with(provider, "purchase")
        payload = str(report.to_dict())

        self.assertNotIn("production-secret", payload)
        self.assertNotIn("development-secret", payload)



    # --- top-up journey: /start -> saldo -> produk -> tambah saldo -> sukses ---
    def test_topup_scenario_reaches_success_and_new_dashboard_balance(self) -> None:
        provider = HarnessProvider()
        provider.balance_value = 0

        report = self.run_with(provider, "topup")

        self.assertEqual("ok", report.results[0].status, report.results[0].detail)
        steps = " ".join(report.results[0].steps)
        self.assertIn("MODE SANDBOX", steps)
        self.assertIn("<b>Saldo</b>", steps)
        self.assertIn("<b>Pilih Produk</b>", steps)
        self.assertIn("<b>Tiket Deposit Dibuat</b>", steps)
        self.assertIn("<b>Saldo Belum Masuk</b>", steps)
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", steps)
        self.assertIn("Rp 200.000", steps)
        self.assertEqual([(200_000, "Flip", "Haidi")], provider.deposits)

    def test_topup_scenario_reports_blocked_when_deposit_is_rejected(self) -> None:
        provider = HarnessProvider()
        provider.deposit_error = ApiError("IP Anda tidak kami kenali", error_code=45)

        report = self.run_with(provider, "topup")

        self.assertEqual("blocked", report.results[0].status)
        self.assertIn("IP", report.results[0].detail)

    def test_topup_scenario_never_offers_the_removed_beli_menu(self) -> None:
        provider = HarnessProvider()

        report = self.run_with(provider, "topup")

        steps = " ".join(report.results[0].steps)
        self.assertNotIn("Beli", steps)

if __name__ == "__main__":
    unittest.main()
