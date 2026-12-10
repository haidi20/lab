from __future__ import annotations

import unittest

from modules.telegram_store.e2e.sandbox_flow import SandboxConfig, run_sandbox_flow

class Product:
    pass

def product(sku="s10"):
    return {
        "buyer_sku_code": sku,
        "product_name": "Telkomsel 10.000",
        "category": "Pulsa",
        "brand": "TELKOMSEL",
        "seller_name": "Digiflazz",
        "price": 10_000,
        "buyer_product_status": True,
        "seller_product_status": True,
    }

class ConnectionErrorProvider:
    """Provider dengan koneksi mati, bukan cuma OSError biasa."""

    def __init__(self) -> None:
        self.balance_value = 0

    def set_mode(self, mode):
        pass

    def balance(self):
        return 0

    def price_list(self, code=None):
        return [product()]

    def create_deposit(self, amount, bank, owner_name):
        raise RuntimeError("Koneksi Digiflazz gagal: proxy 10.0.0.5 ditolak")

    def create_transaction(self, *args, **kwargs):
        return {"price": 10_000, "status": "Pending"}

    def transaction_status(self, *args, **kwargs):
        return {"status": "Pending"}

class TopupConnectionFailureTests(unittest.TestCase):
    def test_topup_scenario_reports_blocked_when_provider_connection_fails(self) -> None:
        config = SandboxConfig(
            telegram_token="telegram-secret",
            username="production-user",
            api_key="production-secret",
            development_key="development-secret",
            sandbox_username="sandbox-user",
        )

        report = run_sandbox_flow(
            config, provider=ConnectionErrorProvider(), scenarios=["topup"]
        )

        self.assertEqual("blocked", report.results[0].status)
        self.assertIn("koneksi", report.results[0].detail.lower())

if __name__ == "__main__":
    unittest.main()
