from __future__ import annotations

import unittest

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.client import ApiError, DigiflazzClient
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 981_001
IP_MESSAGE = "IP Anda tidak kami kenali: 140.213.10.207"
IP_HINT = "Tambahkan IP 140.213.10.207 ke whitelist IP akun Digiflazz."

class RejectingProvider(ScriptedProvider):
    def __init__(self) -> None:
        super().__init__([[product("tsel10", "Telkomsel 10.000")]], balance=1_000_000)
        self.create_response: dict[str, object] = {}
        self.status_response_value: dict[str, object] = {}

    def create_transaction(self, buyer_sku_code, customer_no, ref_id, testing=False):
        self.created.append({"sku": buyer_sku_code, "customer_no": customer_no, "ref_id": ref_id})
        return dict(self.create_response)

    def transaction_status(self, buyer_sku_code, customer_no, ref_id):
        self.status_calls += 1
        return dict(self.status_response_value)

class ProviderRcContractTddTests(unittest.TestCase):
    """Respons provider dengan rc selain 00 bukan transaksi yang berhasil dibuat."""

    def setUp(self) -> None:
        self.provider = RejectingProvider()
        self.service = TelegramStoreService(self.provider, markup_percent=0)

    def test_create_transaction_rejection_does_not_save_pending_order(self) -> None:
        self.provider.create_response = {
            "rc": "45",
            "message": IP_MESSAGE,
            "ip_whitelist_hint": IP_HINT,
        }

        with self.assertRaises(RuntimeError) as context:
            self.service.order("tsel10", "08123456789", chat_id=CHAT_ID)

        self.assertIn(IP_MESSAGE, str(context.exception))
        self.assertEqual([], self.service.orders.find_all())

    def test_create_transaction_rejection_surfaces_ip_whitelist_hint(self) -> None:
        self.provider.create_response = {
            "rc": "45",
            "message": IP_MESSAGE,
            "ip_whitelist_hint": IP_HINT,
        }

        with self.assertRaises(RuntimeError) as context:
            self.service.order("tsel10", "08123456789", chat_id=CHAT_ID)

        self.assertIn("whitelist", str(context.exception).lower())
        self.assertIn("140.213.10.207", str(context.exception))

    def test_create_transaction_success_rc_is_still_saved(self) -> None:
        self.provider.create_response = {
            "rc": "00",
            "price": 10_000,
            "status": "Pending",
            "message": "Pesanan diterima",
        }

        order = self.service.order("tsel10", "08123456789", chat_id=CHAT_ID)

        self.assertEqual("Pending", order["status"])
        self.assertEqual(1, len(self.service.orders.find_all()))

    def pending_order(self) -> dict[str, object]:
        self.provider.create_response = {
            "rc": "00",
            "price": 10_000,
            "status": "Pending",
            "message": "Pesanan diterima",
        }
        return self.service.order("tsel10", "08123456789", chat_id=CHAT_ID)

    def test_status_rejection_keeps_local_order_pending(self) -> None:
        order = self.pending_order()
        self.provider.status_response_value = {"rc": "45", "message": IP_MESSAGE}

        refreshed = self.service.status(order["invoice"])

        self.assertEqual("Pending", refreshed["status"])
        self.assertEqual("Pending", self.service.orders.find(order["invoice"])["status"])

    def test_status_rejection_does_not_reverse_balance_effect(self) -> None:
        order = self.pending_order()
        before = int(self.service.orders.find(order["invoice"])["balance_effect"])
        self.provider.status_response_value = {
            "rc": "45",
            "status": "Gagal",
            "message": IP_MESSAGE,
        }

        self.service.status(order["invoice"])

        after = int(self.service.orders.find(order["invoice"])["balance_effect"])
        self.assertEqual(before, after)

    def test_status_rejection_exposes_provider_error(self) -> None:
        order = self.pending_order()
        self.provider.status_response_value = {
            "rc": "45",
            "message": IP_MESSAGE,
            "ip_whitelist_hint": IP_HINT,
        }

        refreshed = self.service.status(order["invoice"])

        self.assertIn("140.213.10.207", str(refreshed.get("provider_error", "")))
        self.assertIn("whitelist", str(refreshed.get("provider_error", "")).lower())

    def test_status_ok_response_still_updates_order(self) -> None:
        order = self.pending_order()
        self.provider.status_response_value = {
            "rc": "00",
            "status": "Sukses",
            "message": "Transaksi berhasil",
        }

        refreshed = self.service.status(order["invoice"])

        self.assertEqual("Sukses", refreshed["status"])
        self.assertNotIn("provider_error", refreshed)

    def test_bot_status_screen_shows_provider_error(self) -> None:
        order = self.pending_order()
        self.provider.status_response_value = {
            "rc": "45",
            "message": IP_MESSAGE,
            "ip_whitelist_hint": IP_HINT,
        }
        sent: list[str] = []
        bot = TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: sent.append(text),
            answer_callback_query=lambda callback_query_id: None,
        )

        bot.handle_update(
            {"message": {"chat": {"id": CHAT_ID}, "text": f"/status {order['invoice']}"}}
        )

        text = sent[-1]
        self.assertIn("Status: <b>Pending</b>", text)
        self.assertIn("140.213.10.207", text)
        self.assertIn("whitelist", text.lower())

class PriceListConfigContractTests(unittest.TestCase):
    """price-list butuh kredensial production; jangan kirim request kosong."""

    def test_price_list_without_production_key_fails_fast(self) -> None:
        calls: list[tuple[str, str, dict[str, object]]] = []
        client = DigiflazzClient(
            username="store-user",
            api_key="",
            transport=lambda *call: calls.append(call) or {"data": []},
        )

        with self.assertRaises(RuntimeError) as context:
            client.price_list()

        self.assertIn("DIGIFLAZZ_API_KEY", str(context.exception))
        self.assertEqual([], calls)

    def test_price_list_without_production_username_fails_fast(self) -> None:
        calls: list[tuple[str, str, dict[str, object]]] = []
        client = DigiflazzClient(
            username="",
            api_key="production-key",
            transport=lambda *call: calls.append(call) or {"data": []},
        )

        with self.assertRaises(RuntimeError) as context:
            client.price_list()

        self.assertIn("DIGIFLAZZ_USERNAME", str(context.exception))
        self.assertEqual([], calls)

    def test_price_list_with_credentials_still_calls_transport(self) -> None:
        calls: list[tuple[str, str, dict[str, object]]] = []
        client = DigiflazzClient(
            username="store-user",
            api_key="production-key",
            transport=lambda *call: calls.append(call) or {"data": []},
        )

        self.assertEqual([], client.price_list())
        self.assertEqual(1, len(calls))

if __name__ == "__main__":
    unittest.main()
