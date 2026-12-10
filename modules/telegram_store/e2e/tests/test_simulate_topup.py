from __future__ import annotations

import unittest

from modules.telegram_store.e2e.simulate_topup import run_simulation

class SimulateTopupTranscriptTests(unittest.TestCase):
    """Transkrip simulasi deterministik: menu -> top-up -> saldo di info user."""

    def setUp(self) -> None:
        self.transcript = run_simulation(start_balance=0, topup_amount=200_000)

    def stage_text(self, stage: str) -> str:
        for item in self.transcript:
            if item.stage == stage:
                return item.text
        self.fail(f"Stage {stage!r} tidak ada di transkrip: {[i.stage for i in self.transcript]}")

    def test_transcript_covers_every_stage_in_order(self) -> None:
        self.assertEqual(
            [
                "start",
                "tambahsaldo",
                "nominal",
                "bank",
                "ticket",
                "check-pending",
                "check-success",
                "start-after",
            ],
            [item.stage for item in self.transcript],
        )

    def test_start_shows_sandbox_label_balance_then_products(self) -> None:
        text = self.stage_text("start")
        self.assertIn("MODE SANDBOX", text)
        self.assertIn("<b>Saldo</b>", text)
        self.assertIn("<b>Pilih Produk</b>", text)
        self.assertLess(text.index("<b>Saldo</b>"), text.index("<b>Pilih Produk</b>"))
        self.assertNotIn("Beli", text)

    def test_pending_check_keeps_balance_and_offers_retry(self) -> None:
        text = self.stage_text("check-pending")
        self.assertIn("<b>Saldo Belum Masuk</b>", text)
        self.assertIn("Rp 0", text)
        self.assertIn("Cek Saldo Masuk", self.transcript[5].labels)

    def test_success_confirms_amount_and_new_balance(self) -> None:
        text = self.stage_text("check-success")
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", text)
        self.assertIn("Rp 200.000", text)
        self.assertEqual(
            ["Daftar Produk", "Tambah Saldo Lagi", "Menu Utama"],
            self.transcript[6].labels,
        )

    def test_info_user_shows_the_credited_balance_after_topup(self) -> None:
        text = self.stage_text("start-after")
        section = text.split("<b>Saldo</b>", 1)[1].split("<b>Pilih Produk</b>", 1)[0]
        self.assertIn("Rp 200.000", section)
        self.assertIn("<b>Pilih Produk</b>", text)

    def test_every_keyboard_fits_telegram_callback_limit(self) -> None:
        for item in self.transcript:
            for row in item.markup.get("inline_keyboard", []):
                for button in row:
                    data = button.get("callback_data")
                    if data is None:
                        continue
                    self.assertLessEqual(len(str(data).encode("utf-8")), 64, item.stage)

if __name__ == "__main__":
    unittest.main()
