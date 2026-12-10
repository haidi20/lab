from __future__ import annotations

import unittest

from modules.telegram_store.diagnose import provider_from_env
from modules.telegram_store.diagnose import diagnose

class RealDiagnoseTests(unittest.TestCase):
    """Diagnosa provider nyata; opt-in lewat DIGIFLAZZ_REAL_TESTS=1."""

    @classmethod
    def setUpClass(cls) -> None:
        import os
        if os.environ.get("DIGIFLAZZ_REAL_TESTS", "0") != "1":
            raise unittest.SkipTest("Real diagnose requires DIGIFLAZZ_REAL_TESTS=1")
        cls.provider = provider_from_env(".env")

    def test_real_diagnose_returns_classified_probes(self) -> None:
        report = diagnose(self.provider)

        statuses = {probe["name"]: probe["status"] for probe in report["probes"]}
        self.assertIn("egress-ip", statuses)
        self.assertIn("cek-saldo", statuses)
        self.assertIn("price-list", statuses)
        self.assertTrue(
            all(status in {"ok", "blocked", "failed"} for status in statuses.values())
        )

    def test_real_diagnose_blocked_probes_have_next_actions(self) -> None:
        report = diagnose(self.provider)

        blocked = [p for p in report["probes"] if p["status"] == "blocked"]
        if blocked:
            self.assertTrue(report["next_actions"])

if __name__ == "__main__":
    unittest.main()
