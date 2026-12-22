from __future__ import annotations

import unittest

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 997_101


class OrderedProvider(ScriptedProvider):
    """Provider yang mencatat urutan pemanggilan ke daftar bersama."""

    def __init__(self, events: list[str]) -> None:
        super().__init__([[product("tsel10", "Telkomsel 10.000", price=10_000)]])
        self.events = events

    def price_list(self, code: str | None = None):
        self.events.append("provider")
        return super().price_list(code)


class FailingProvider(OrderedProvider):
    def price_list(self, code: str | None = None):
        self.events.append("provider")
        raise RuntimeError("penyedia sedang lambat")


class UiFaseA1Tests(unittest.TestCase):
    """Fase A1: callback dijawab lebih dulu dan layar galat punya jalan pulang."""

    def bot(
        self, provider: ScriptedProvider, events: list[str]
    ) -> TelegramStoreBot:
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        return TelegramStoreBot(
            token="token",
            service=TelegramStoreService(provider),
            bot_username="@hn_assistent_bot",
            send_message=lambda c, t, m=None: self.sent.append((c, t, m)),
            answer_callback_query=lambda q: events.append("ack"),
            mode="sandbox",
        )

    def click(self, bot: TelegramStoreBot, data: str) -> None:
        bot.handle_update(
            {
                "callback_query": {
                    "id": "cb-1",
                    "data": data,
                    "message": {"message_id": 1, "chat": {"id": CHAT_ID}},
                }
            }
        )

    def inline_buttons(self) -> list[str]:
        markup = self.sent[-1][2] or {}
        rows = markup.get("inline_keyboard") or []
        return [str(button.get("callback_data")) for row in rows for button in row]

    def test_callback_dijawab_sebelum_kerja_berat(self) -> None:
        events: list[str] = []
        bot = self.bot(OrderedProvider(events), events)

        self.click(bot, "/produk")

        self.assertIn("ack", events)
        self.assertLess(
            events.index("ack"),
            events.index("provider"),
            "callback harus dijawab sebelum penyedia dipanggil",
        )

    def test_layar_galat_produk_punya_tombol_menu(self) -> None:
        events: list[str] = []
        bot = self.bot(FailingProvider(events), events)

        self.click(bot, "/produk")

        self.assertIn("/start", self.inline_buttons())

    def test_produk_tidak_ada_di_daftar_punya_tombol_menu(self) -> None:
        events: list[str] = []
        bot = self.bot(OrderedProvider(events), events)
        self.click(bot, "/produk")

        self.click(bot, "99")

        self.assertIn("/start", self.inline_buttons())


if __name__ == "__main__":
    unittest.main()
