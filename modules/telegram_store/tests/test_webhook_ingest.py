from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore
from modules.telegram_store.tests.helpers import ScriptedProvider, product, sign_for
from modules.telegram_store.webhook_server import WebhookServer

USERNAME = "store-user"
API_KEY = "store-key"


class WebhookIngestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SQLiteOrderStore(Path(self.directory.name) / "store.sqlite3")
        self.addCleanup(self.store.close)
        self.provider = ScriptedProvider([[product("tsel10", "Telkomsel 10.000")]])
        self.service = TelegramStoreService(
            self.provider,
            orders=self.store,
            markup_percent=10,
            digiflazz_username=USERNAME,
            digiflazz_api_key=API_KEY,
        )
        self.server = WebhookServer(("127.0.0.1", 0), self.service, signature_header="X-Digiflazz-Sign")
        self.port = self.server.server_address[1]
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.daemon = True
        self.thread.start()

    def post(self, payload: dict[str, object] | list[object], signature: str | None) -> tuple[int, dict[str, object]]:
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/webhook/digiflazz",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({} if signature is None else {"X-Digiflazz-Sign": signature}),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def notify(self, invoice: str, status: str, message: str = "") -> tuple[int, dict[str, object]]:
        payload = {"ref_id": invoice, "status": status, "message": message}
        return self.post(payload, sign_for(USERNAME, API_KEY, invoice))

    def test_success_notification_writes_single_purchase_ledger(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        status, body = self.notify(order["invoice"], "Sukses", "Transaksi berhasil")
        self.assertEqual(200, status)
        self.assertTrue(body["updated"])
        entries = self.store.ledger_entries(order["invoice"])
        self.assertEqual(1, len(entries))
        self.assertEqual("purchase", entries[0]["event_type"])
        self.assertEqual("Sukses", self.store.find(order["invoice"])["status"])

    def test_repeated_success_notification_keeps_ledger_single(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.notify(order["invoice"], "Sukses", "Transaksi berhasil")
        status, body = self.notify(order["invoice"], "Sukses", "Transaksi berhasil")
        self.assertEqual(200, status)
        self.assertFalse(body["updated"])
        self.assertEqual(1, len(self.store.ledger_entries(order["invoice"])))

    def test_failure_notification_writes_reversal_ledger(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.notify(order["invoice"], "Gagal", "Saldo habis")
        entries = self.store.ledger_entries(order["invoice"])
        self.assertEqual("reversal", entries[0]["event_type"])
        self.assertEqual(int(order["sale_price"]), entries[0]["amount"])

    def test_notification_after_success_is_applied_on_top(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.notify(order["invoice"], "Sukses", "Transaksi berhasil")
        status, body = self.notify(order["invoice"], "Gagal", "Refund dari Digiflazz")
        self.assertEqual(200, status)
        self.assertTrue(body["updated"])
        self.assertEqual("Gagal", self.store.find(order["invoice"])["status"])

    def test_unknown_invoice_with_valid_signature_returns_not_found(self) -> None:
        status, body = self.notify("HN-TIDAK-ADA", "Sukses")
        self.assertEqual(404, status)
        self.assertEqual("unknown_invoice", body["error"])

    def test_non_object_payload_is_rejected(self) -> None:
        status, body = self.post([{"ref_id": "HN-1"}], sign_for(USERNAME, API_KEY, "HN-1"))
        self.assertEqual(400, status)
        self.assertEqual("invalid_payload", body["error"])

    def test_notification_is_written_to_audit_log(self) -> None:
        order = self.service.order("tsel10", "081234567890")
        self.notify(order["invoice"], "Sukses", "Transaksi berhasil")
        audits = self.store.audit_logs()
        self.assertTrue(any(entry["status"] == "Sukses" for entry in audits))


if __name__ == "__main__":
    unittest.main()
