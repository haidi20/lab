from __future__ import annotations

import re
import unittest
from pathlib import Path

from modules.telegram_store import bot as bot_module
from modules.telegram_store.bot import (
    BOT_COMMANDS,
    MENU_KEYBOARD,
    TOPUP_AGAIN_LABEL,
    TOPUP_MENU_LABEL,
    deposit_success_keyboard,
    start_dashboard_keyboard,
)
from modules.telegram_store.tests.helpers import product


def _labels(markup: dict[str, object]) -> list[str]:
    return [
        str(button.get("text", ""))
        for row in markup.get("inline_keyboard", [])
        for button in row
    ]


class TopUpLabelSpacingTddTests(unittest.TestCase):
    """Tulisan "Tambah Saldo" di menu wajib punya spasi yang eksplisit.

    Semua tombol tambah saldo memakai satu konstanta supaya tidak ada
    varian menempel seperti "TambahSaldo" yang lolos ke UI.
    """

    def test_menu_label_is_tambah_saldo_with_a_space(self) -> None:
        self.assertEqual("Tambah Saldo", TOPUP_MENU_LABEL)
        self.assertEqual("Tambah Saldo Lagi", TOPUP_AGAIN_LABEL)

    def test_labels_have_exactly_one_space_and_no_glued_form(self) -> None:
        for label in (TOPUP_MENU_LABEL, TOPUP_AGAIN_LABEL):
            self.assertIn(" ", label)
            self.assertNotIn("  ", label)
            self.assertNotIn("TambahSaldo", label)
            self.assertNotRegex(label, r"Tambah\s*$")

    def test_static_menu_uses_the_spaced_label(self) -> None:
        self.assertIn(TOPUP_MENU_LABEL, _labels(MENU_KEYBOARD))

    def test_start_dashboard_uses_the_spaced_label(self) -> None:
        markup = start_dashboard_keyboard([product("tsel10", "Telkomsel 10.000")])
        self.assertIn(TOPUP_MENU_LABEL, _labels(markup))

    def test_deposit_success_uses_the_spaced_again_label(self) -> None:
        self.assertIn(TOPUP_AGAIN_LABEL, _labels(deposit_success_keyboard()))

    def test_slash_menu_description_has_a_space(self) -> None:
        commands = {item["command"]: item["description"] for item in BOT_COMMANDS}
        description = commands.get("tambahsaldo", "")
        self.assertEqual("Tambah saldo", description)
        self.assertIn(" ", description)
        self.assertNotIn("TambahSaldo", description)

    def test_bot_module_source_has_no_glued_tambah_saldo_literal(self) -> None:
        source = Path(bot_module.__file__).read_text(encoding="utf-8")
        # Literal UI apa pun tidak boleh menulis "TambahSaldo" tanpa spasi.
        self.assertIsNone(re.search(r"Tambah[A-Za-z]", source))
        self.assertIsNone(re.search(r"Saldo[A-Za-z]", source))


if __name__ == "__main__":
    unittest.main()
