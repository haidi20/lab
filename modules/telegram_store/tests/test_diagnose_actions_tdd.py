from __future__ import annotations

import unittest

from modules.telegram_store.diagnose import diagnose

class FakeProvider:
    def balance(self) -> int:
        raise RuntimeError("Koneksi Digiflazz gagal: proxy 10.0.0.5 ditolak")

    def price_list(self, code=None):
        return [{"buyer_sku_code": "tsel10"}]

class DiagnoseActionTests(unittest.TestCase):
    def test_connection_failure_points_to_proxy_setting(self) -> None:
        report = diagnose(FakeProvider(), egress_ip=lambda: "1.2.3.4")

        actions = " ".join(report["next_actions"]).lower()
        self.assertIn("digiflazz_proxy_url", actions)
        self.assertIn("koneksi", actions)

if __name__ == "__main__":
    unittest.main()
