from __future__ import annotations

import hashlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot, split_message
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product
from modules.telegram_store.webhook_server import WebhookServer

GROUP_ID = -100_555_000_111
OTHER_GROUP_ID = -100_555_000_222
USERNAME = "sandbox-user"
API_KEY = "sandbox-key"

class TelegramLimitsAndGroupTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider(
            [[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000
        )
        self.service = TelegramStoreService(
            self.provider,
            orders=self.store,
            digiflazz_username=USERNAME,
            digiflazz_api_key=API_KEY,
        )
        self.sent: list[str] = []
        self.bot = TelegramStoreBot(
            token="token",
            service=self.service,
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
        )

    def pay(self, chat_id: int) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-pay-{chat_id}",
                    "data": "v1:pay",
                    "message": {"chat": {"id": chat_id}},
                }
            }
        )

    def test_long_message_is_split_below_telegram_limit(self) -> None:
        text = "\n".join(f"baris {index} " + "x" * 120 for index in range(200))

        parts = split_message(text)

        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(part) <= 4096 for part in parts))
        self.assertEqual(text, "\n".join(parts))
        self.assertTrue(all(part.strip() for part in parts))

    def test_single_long_line_is_split_without_losing_text(self) -> None:
        text = "y" * 10_000

        parts = split_message(text)

        self.assertTrue(all(len(part) <= 4096 for part in parts))
        self.assertEqual(text, "".join(parts))

    def test_group_chat_state_and_invoice_are_isolated(self) -> None:
        self.bot.handle_update(
            {"message": {"chat": {"id": GROUP_ID}, "text": "/pilih tsel10"}}
        )
        self.bot.handle_update(
            {"message": {"chat": {"id": GROUP_ID}, "text": "081234567890"}}
        )
        self.pay(GROUP_ID)
        first = self.sent[-1].split("Invoice: <code>", 1)[1].split("</code>", 1)[0]
        self.bot.handle_update(
            {"message": {"chat": {"id": OTHER_GROUP_ID}, "text": "/pilih tsel10"}}
        )
        self.bot.handle_update(
            {"message": {"chat": {"id": OTHER_GROUP_ID}, "text": "081234567890"}}
        )
        self.pay(OTHER_GROUP_ID)
        second = self.sent[-1].split("Invoice: <code>", 1)[1].split("</code>", 1)[0]

        self.assertNotEqual(first, second)
        self.assertEqual(GROUP_ID, self.store.find(first)["chat_id"])
        self.assertEqual(OTHER_GROUP_ID, self.store.find(second)["chat_id"])

        self.bot.handle_update(
            {"message": {"chat": {"id": OTHER_GROUP_ID}, "text": f"/status {first}"}}
        )
        self.assertIn("Invoice tidak ditemukan", self.sent[-1])

    def test_simultaneous_duplicate_webhooks_apply_once(self) -> None:
        order = self.service.order("tsel10", "081234567890", chat_id=GROUP_ID)
        payload = {"ref_id": order["invoice"], "status": "Sukses", "message": "ok"}
        signature = hashlib.md5(
            f"{USERNAME}{API_KEY}{order['invoice']}".encode()
        ).hexdigest()
        server = WebhookServer(
            ("127.0.0.1", 0),
            self.service,
            signature_header="X-Digiflazz-Sign",
        )
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        results: list[int] = []

        def post() -> None:
            import json

            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/webhook/digiflazz",
                data=json.dumps(payload).encode(),
                headers={
                    "Content-Type": "application/json",
                    "X-Digiflazz-Sign": signature,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=5) as response:
                    results.append(response.status)
            except urllib.error.HTTPError as error:
                results.append(error.code)

        threads = [threading.Thread(target=post) for _ in range(4)]
        for worker in threads:
            worker.start()
        for worker in threads:
            worker.join(timeout=5)

        entries = self.store.ledger_entries(order["invoice"])
        self.assertEqual(1, len(entries))
        self.assertEqual("Sukses", self.store.find(order["invoice"])["status"])
        self.assertEqual(4, len(results))
        self.assertIn(200, results)

if __name__ == "__main__":
    unittest.main()
