from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import InMemoryOrderStore, TelegramStoreService
from modules.telegram_store.store import SQLiteOrderStore

CHAT_ID = 970_001


class DepositProvider:
    def __init__(self, balance: int = 1_000_000) -> None:
        self.balance_value = balance
        self.balance_calls = 0
        self.balance_error: Exception | None = None
        self.deposit_requests: list[tuple[int, str, str]] = []
        self.deposit_response: dict[str, object] | None = None
        self._notes = 0

    def balance(self) -> int:
        self.balance_calls += 1
        if self.balance_error is not None:
            raise self.balance_error
        return self.balance_value

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.deposit_requests.append((amount, bank, owner_name))
        if self.deposit_response is not None:
            return dict(self.deposit_response)
        self._notes += 1
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount + 1,
            "notes": f"DEP-TEST-{self._notes}",
        }


class DepositFlowTddTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store_path = Path(self.directory.name) / "store.sqlite3"
        self.store = SQLiteOrderStore(self.store_path)
        self.addCleanup(self.store.close)
        self.provider = DepositProvider()
        self.service = TelegramStoreService(self.provider, orders=self.store)
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.bot = self.make_bot()

    def make_bot(self, **kwargs) -> TelegramStoreBot:
        return TelegramStoreBot(
            token="token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=self.store,
            **kwargs,
        )

    def click(self, data: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update(
            {
                "callback_query": {
                    "id": f"cb-{len(self.sent)}",
                    "data": data,
                    "message": {"chat": {"id": chat_id}},
                }
            }
        )

    def send(self, text: str, chat_id: int = CHAT_ID) -> None:
        self.bot.handle_update({"message": {"chat": {"id": chat_id}, "text": text}})

    def last_text(self) -> str:
        return self.sent[-1][1]

    def last_markup(self) -> dict[str, object]:
        return self.sent[-1][2] or {}

    def callbacks(self) -> list[str]:
        return [
            str(button["callback_data"])
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]

    def start_flow(self, amount: int = 200_000, bank: str = "BCA", owner: str | None = "Haidi") -> str:
        self.click("/tambahsaldo")
        self.click(f"/isidaldo {amount}")
        self.click(f"/bank {amount} {bank}")
        if owner is not None:
            self.send(owner)
        return self.ticket_no(self.last_text())

    @staticmethod
    def ticket_no(text: str) -> str:
        return text.split("Berita transfer: <code>", 1)[1].split("</code>", 1)[0]

    def credit(self, ticket_no: str) -> int:
        ticket = self.store.find_deposit(ticket_no)
        amount = int(ticket["amount"])
        self.provider.balance_value += amount
        return amount

    def test_menu_click_shows_tambah_saldo_menu(self) -> None:
        self.click("/tambahsaldo")

        text = self.last_text()
        self.assertIn("<b>Tambah Saldo</b>", text)
        self.assertIn("Saldo saat ini: <code>Rp 1.000.000</code>", text)
        callbacks = self.callbacks()
        self.assertIn("/isidaldo 200000", callbacks)
        self.assertIn("/nominal", callbacks)

    def test_nominal_click_shows_bank_choices(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")

        self.assertIn("<b>Pilih Bank</b>", self.last_text())
        callbacks = self.callbacks()
        self.assertIn("/bank 200000 BCA", callbacks)
        self.assertIn("/bank 200000 Flip", callbacks)
        self.assertIn("/bank 200000 ShopeePay", callbacks)

    def test_bank_click_asks_owner_name(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")

        text = self.last_text()
        self.assertIn("<b>Deposit Rp 200.000</b>", text)
        self.assertIn("Bank: <b>BCA</b>", text)
        self.assertIn("Kirim nama pemilik rekening.", text)

    def test_full_flow_creates_ticket_and_confirmation_button(self) -> None:
        ticket_no = self.start_flow()

        text = self.last_text()
        self.assertIn("<b>Tiket Deposit Dibuat</b>", text)
        self.assertIn("Bank: <code>BCA</code>", text)
        self.assertIn("Nominal transfer: <code>Rp 200.001</code>", text)
        self.assertIn(f"/ceksaldo {ticket_no}", self.callbacks())

        ticket = self.store.find_deposit(ticket_no)
        self.assertEqual("Pending", ticket["status"])
        self.assertEqual(CHAT_ID, ticket["chat_id"])
        self.assertEqual(1_000_000, ticket["balance_before"])
        self.assertEqual(200_001, ticket["amount"])

    def test_confirmation_after_balance_credit_reports_success(self) -> None:
        ticket_no = self.start_flow()
        credited = self.credit(ticket_no)
        self.click(f"/ceksaldo {ticket_no}")

        text = self.last_text()
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", text)
        self.assertIn("Nominal: <code>Rp 200.001</code>", text)
        self.assertIn("Saldo sekarang: <code>Rp 1.200.001</code>", text)
        self.assertEqual(200_001, credited)

        ticket = self.store.find_deposit(ticket_no)
        self.assertEqual("Sukses", ticket["status"])
        self.assertEqual(1_200_001, ticket["balance_after"])

    def test_confirmation_before_credit_keeps_ticket_pending(self) -> None:
        ticket_no = self.start_flow()
        self.click(f"/ceksaldo {ticket_no}")

        text = self.last_text()
        self.assertIn("<b>Saldo Belum Masuk</b>", text)
        self.assertIn("Saldo saat ini: <code>Rp 1.000.000</code>", text)
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])

    def test_confirmation_is_idempotent(self) -> None:
        ticket_no = self.start_flow()
        self.credit(ticket_no)
        self.click(f"/ceksaldo {ticket_no}")
        balance_calls = self.provider.balance_calls

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("<b>Deposit Sudah Dikonfirmasi</b>", self.last_text())
        self.assertEqual(balance_calls, self.provider.balance_calls)
        self.assertEqual("Sukses", self.store.find_deposit(ticket_no)["status"])

    def test_confirmation_after_restart_still_works(self) -> None:
        ticket_no = self.start_flow()
        self.credit(ticket_no)

        restarted_store = SQLiteOrderStore(self.store_path)
        self.addCleanup(restarted_store.close)
        restarted_service = TelegramStoreService(self.provider, orders=restarted_store)
        restarted_sent: list[tuple[int, str, dict[str, object] | None]] = []
        restarted_bot = TelegramStoreBot(
            token="token",
            service=restarted_service,
            bot_username="@hn_assistent_bot",
            send_message=lambda chat_id, text, reply_markup=None: restarted_sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
            update_offset_store=restarted_store,
        )

        restarted_bot.handle_update(
            {
                "callback_query": {
                    "id": "cb-restart",
                    "data": f"/ceksaldo {ticket_no}",
                    "message": {"chat": {"id": CHAT_ID}},
                }
            }
        )

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", restarted_sent[-1][1])
        self.assertEqual("Sukses", restarted_store.find_deposit(ticket_no)["status"])

    def test_configured_owner_name_creates_ticket_without_prompt(self) -> None:
        self.bot = self.make_bot(deposit_owner_name="Haidi")
        ticket_no = self.start_flow(owner=None)

        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())
        self.assertEqual([(200_000, "BCA", "Haidi")], self.provider.deposit_requests)
        self.assertNotIn("Kirim nama pemilik rekening.", "\n".join(text for _, text, _ in self.sent))
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])

    def test_manual_nominal_flow_creates_ticket_and_confirms(self) -> None:
        self.click("/tambahsaldo")
        self.click("/nominal")
        self.assertIn("Kirim nominal deposit.", self.last_text())
        self.send("300000")
        self.assertIn("<b>Pilih Bank</b>", self.last_text())
        self.click("/bank 300000 BCA")
        self.send("Haidi")
        ticket_no = self.ticket_no(self.last_text())

        self.assertEqual([(300_000, "BCA", "Haidi")], self.provider.deposit_requests)
        self.credit(ticket_no)
        self.click(f"/ceksaldo {ticket_no}")
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())

    def test_manual_nominal_below_minimum_is_rejected(self) -> None:
        self.click("/tambahsaldo")
        self.click("/nominal")
        self.send("100000")

        self.assertIn("Minimal deposit Digiflazz adalah Rp 200.000.", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

    def test_invalid_manual_nominal_is_rejected(self) -> None:
        self.click("/tambahsaldo")
        self.click("/nominal")
        self.send("abc")

        self.assertIn("Nominal deposit tidak valid", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

    def test_owner_name_after_manual_nominal_creates_ticket(self) -> None:
        self.click("/tambahsaldo")
        self.click("/nominal")
        self.send("300000")
        self.click("/bank 300000 BCA")
        self.send("Haidi")

        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())
        self.assertEqual([(300_000, "BCA", "Haidi")], self.provider.deposit_requests)

    def test_manual_nominal_with_thousand_separators_is_accepted(self) -> None:
        self.click("/tambahsaldo")
        self.click("/nominal")
        self.send("250.000")

        self.assertIn("<b>Pilih Bank</b>", self.last_text())
        self.assertIn("/bank 250000 BCA", self.callbacks())

    def test_manual_nominal_works_after_catalog_is_loaded(self) -> None:
        self.bot.set_catalog(
            CHAT_ID,
            [
                {
                    "product_name": "Telkomsel 10.000",
                    "buyer_sku_code": "tsel10",
                    "price": 10_000,
                    "brand": "Telkomsel",
                }
            ],
        )

        self.click("/tambahsaldo")
        self.click("/nominal")
        self.send("300000")

        self.assertIn("<b>Pilih Bank</b>", self.last_text())
        self.assertIn("/bank 300000 BCA", self.callbacks())

    def test_unsupported_bank_is_rejected_before_ticket_creation(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BSI")

        self.assertIn("Bank tidak didukung", self.last_text())
        self.assertNotIn("Kirim nama pemilik rekening.", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

    def test_sandbox_rejects_production_only_bank(self) -> None:
        self.bot = self.make_bot(mode="sandbox")
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")

        self.assertIn("Bank tidak didukung", self.last_text())
        self.assertNotIn("Kirim nama pemilik rekening.", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

    def test_isidaldo_rejects_unsupported_bank_directly(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000 BSI")

        self.assertIn("Bank tidak didukung", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

    def test_isidaldo_with_owner_name_creates_ticket(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000 BCA Haidi")

        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())
        self.assertEqual([(200_000, "BCA", "Haidi")], self.provider.deposit_requests)
        self.assertIn("/ceksaldo", "\n".join(self.callbacks()))

    def test_new_nominal_overrides_bank_waiting_for_owner_name(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.assertIn("Kirim nama pemilik rekening.", self.last_text())

        self.click("/isidaldo 500000")
        self.assertIn("<b>Pilih Bank</b>", self.last_text())
        self.assertIn("Rp 500.000", self.last_text())

        self.send("Haidi")
        self.assertEqual([], self.provider.deposit_requests)

        self.click("/bank 500000 BCA")
        self.send("Haidi")
        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())
        self.assertIn("Rp 500.001", self.last_text())
        self.assertEqual([(500_000, "BCA", "Haidi")], self.provider.deposit_requests)

    def test_new_nominal_overrides_bank_when_owner_name_is_configured(self) -> None:
        self.bot = self.make_bot(deposit_owner_name="Haidi")
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())

        self.click("/isidaldo 1000000")
        self.click("/bank 1000000 BCA")

        self.assertIn("Rp 1.000.001", self.last_text())
        self.assertEqual(
            [(200_000, "BCA", "Haidi"), (1_000_000, "BCA", "Haidi")],
            self.provider.deposit_requests,
        )

    def test_manual_nominal_overrides_bank_waiting_for_owner_name(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")

        self.click("/nominal")
        self.send("750.000")
        self.click("/bank 750000 Flip")
        self.send("Haidi")

        self.assertIn("Rp 750.001", self.last_text())
        self.assertEqual([(750_000, "Flip", "Haidi")], self.provider.deposit_requests)

    def test_blank_owner_name_is_rejected_and_bank_kept(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")

        self.send("   ")

        self.assertIn("Nama pemilik rekening wajib diisi", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

        self.send("Haidi")
        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())
        self.assertEqual([(200_000, "BCA", "Haidi")], self.provider.deposit_requests)

    def test_owner_name_with_extra_whitespace_is_trimmed(self) -> None:
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")

        self.send("  Haidi Pratama  ")

        self.assertEqual([(200_000, "BCA", "Haidi Pratama")], self.provider.deposit_requests)

    def test_confirmation_accepts_overpayment(self) -> None:
        ticket_no = self.start_flow()
        self.provider.balance_value += 500_000

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())
        ticket = self.store.find_deposit(ticket_no)
        self.assertEqual("Sukses", ticket["status"])
        self.assertEqual(1_500_000, ticket["balance_after"])

    def test_confirmation_ignores_extra_arguments(self) -> None:
        ticket_no = self.start_flow()
        self.credit(ticket_no)

        self.click(f"/ceksaldo {ticket_no} tambahan")

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())
        self.assertEqual("Sukses", self.store.find_deposit(ticket_no)["status"])

    def test_configured_owner_name_skips_prompt_on_isidaldo_bank_form(self) -> None:
        self.bot = self.make_bot(deposit_owner_name="Haidi")

        self.click("/isidaldo 200000 BCA")

        self.assertIn("<b>Tiket Deposit Dibuat</b>", self.last_text())
        self.assertEqual([(200_000, "BCA", "Haidi")], self.provider.deposit_requests)
        self.assertNotIn("Kirim nama pemilik rekening.", self.last_text())

    def test_isidaldo_bank_form_without_config_still_prompts(self) -> None:
        self.click("/isidaldo 200000 BCA")

        self.assertIn("Kirim nama pemilik rekening.", self.last_text())
        self.assertEqual([], self.provider.deposit_requests)

    def test_provider_response_without_amount_uses_requested_nominal(self) -> None:
        self.provider.deposit_response = {
            "rc": "00",
            "bank": "BCA",
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "notes": "DEP-NOAMOUNT",
        }
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.send("Haidi")

        ticket = self.store.find_deposit("DEP-NOAMOUNT")
        self.assertEqual(200_000, ticket["amount"])
        self.assertIn("Rp 200.000", self.last_text())

        self.click("/ceksaldo DEP-NOAMOUNT")
        self.assertIn("<b>Saldo Belum Masuk</b>", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit("DEP-NOAMOUNT")["status"])

    def test_ticket_without_nominal_is_not_confirmed(self) -> None:
        self.store.save_deposit(
            {
                "rc": "00",
                "bank": "BCA",
                "payment_method": "Virtual Account",
                "account_no": "8808 1234 5678",
                "notes": "DEP-ZERO",
                "status": "Pending",
                "balance_before": 1_000_000,
            }
        )

        self.click("/ceksaldo DEP-ZERO")

        self.assertIn("Nominal tiket tidak tersedia", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit("DEP-ZERO")["status"])

    def test_confirmation_works_after_switching_mode(self) -> None:
        ticket_no = self.start_flow()
        self.bot = self.make_bot(mode="sandbox")
        self.credit(ticket_no)

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())
        self.assertEqual("Sukses", self.store.find_deposit(ticket_no)["status"])

    def test_already_confirmed_ticket_without_balance_after_still_answers(self) -> None:
        self.store.save_deposit(
            {
                "rc": "00",
                "bank": "BCA",
                "payment_method": "Virtual Account",
                "account_no": "8808 1234 5678",
                "amount": 200_001,
                "notes": "DEP-OLD-SUKSES",
                "status": "Sukses",
            }
        )

        self.click("/ceksaldo DEP-OLD-SUKSES")

        text = self.last_text()
        self.assertIn("<b>Deposit Sudah Dikonfirmasi</b>", text)
        self.assertIn("Rp 200.001", text)
        self.assertIn("<b>tidak tersedia</b>", text)

    def test_provider_deposit_rejection_is_reported(self) -> None:
        self.provider.deposit_response = {"rc": "01", "message": "Bank tidak didukung"}

        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")
        self.click("/bank 200000 BCA")
        self.send("Haidi")

        self.assertIn("Bank tidak didukung", self.last_text())
        self.assertEqual([(200_000, "BCA", "Haidi")], self.provider.deposit_requests)

    def test_confirmation_handles_balance_error(self) -> None:
        ticket_no = self.start_flow()
        self.provider.balance_error = RuntimeError("saldo down")

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("Cek saldo gagal: saldo down", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])

    def test_confirmation_unknown_ticket_is_reported(self) -> None:
        self.click("/ceksaldo TIDAKADA")

        self.assertIn("Tiket deposit tidak ditemukan", self.last_text())

    def test_confirmation_without_ticket_argument_shows_format(self) -> None:
        self.click("/ceksaldo")

        self.assertIn("Format: /ceksaldo", self.last_text())

    def test_confirmation_on_store_without_deposit_support_is_reported(self) -> None:
        service = TelegramStoreService(self.provider, orders=InMemoryOrderStore())
        sent: list[tuple[int, str, dict[str, object] | None]] = []
        bot = TelegramStoreBot(
            token="token",
            service=service,
            send_message=lambda chat_id, text, reply_markup=None: sent.append(
                (chat_id, text, reply_markup)
            ),
            answer_callback_query=lambda callback_query_id: None,
        )

        bot.handle_update({"message": {"chat": {"id": CHAT_ID}, "text": "/ceksaldo DEP-1"}})

        self.assertIn("Tiket deposit tidak ditemukan", sent[-1][1])

    def test_confirmation_without_baseline_reports_unknown(self) -> None:
        self.provider.balance_error = RuntimeError("saldo awal gagal")
        ticket_no = self.start_flow()
        self.assertNotIn("balance_before", self.store.find_deposit(ticket_no))

        self.provider.balance_error = None
        self.provider.balance_value = 1_250_000
        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("Saldo awal tiket tidak tersedia", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])

    def test_ticket_created_before_baseline_feature_still_usable(self) -> None:
        self.store.save_deposit(
            {
                "rc": "00",
                "bank": "BCA",
                "payment_method": "Virtual Account",
                "account_no": "8808 1234 5678",
                "amount": 200_001,
                "notes": "DEP-LEGACY",
                "status": "Pending",
            }
        )

        self.click("/ceksaldo DEP-LEGACY")

        self.assertIn("Saldo awal tiket tidak tersedia", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit("DEP-LEGACY")["status"])

    def test_sandbox_mode_offers_personal_banks_and_confirms(self) -> None:
        self.bot = self.make_bot(mode="sandbox")
        self.click("/tambahsaldo")
        self.click("/isidaldo 200000")

        callbacks = self.callbacks()
        self.assertIn("/bank 200000 Flip", callbacks)
        self.assertIn("/bank 200000 ShopeePay", callbacks)
        self.assertNotIn("/bank 200000 BCA", callbacks)

        self.click("/bank 200000 Flip")
        self.send("Haidi")
        ticket_no = self.ticket_no(self.last_text())
        self.credit(ticket_no)
        self.click(f"/ceksaldo {ticket_no}")
        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())

    def test_confirmation_does_not_confirm_when_balance_drops(self) -> None:
        ticket_no = self.start_flow()
        self.provider.balance_value -= 50_000

        self.click(f"/ceksaldo {ticket_no}")

        self.assertIn("<b>Saldo Belum Masuk</b>", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])

    def test_second_ticket_stays_pending_when_first_is_confirmed(self) -> None:
        first_ticket = self.start_flow()
        second_ticket = self.start_flow()
        self.assertNotEqual(first_ticket, second_ticket)

        self.credit(first_ticket)
        self.click(f"/ceksaldo {first_ticket}")

        self.assertEqual("Sukses", self.store.find_deposit(first_ticket)["status"])
        self.assertEqual("Pending", self.store.find_deposit(second_ticket)["status"])

        self.click(f"/ceksaldo {second_ticket}")
        self.assertIn("<b>Saldo Belum Masuk</b>", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit(second_ticket)["status"])

        self.credit(second_ticket)
        self.click(f"/ceksaldo {second_ticket}")

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())
        self.assertEqual("Sukses", self.store.find_deposit(second_ticket)["status"])

    def test_confirmation_rejects_ticket_from_another_chat(self) -> None:
        ticket_no = self.start_flow()
        self.credit(ticket_no)
        self.provider.balance_calls = 0

        self.click(f"/ceksaldo {ticket_no}", chat_id=CHAT_ID + 1)

        self.assertIn("Tiket deposit ini bukan milik chat ini", self.last_text())
        self.assertEqual("Pending", self.store.find_deposit(ticket_no)["status"])
        self.assertEqual(0, self.provider.balance_calls)

    def test_confirmation_allows_legacy_ticket_without_chat_id(self) -> None:
        self.store.save_deposit(
            {
                "rc": "00",
                "bank": "BCA",
                "payment_method": "Virtual Account",
                "account_no": "8808 1234 5678",
                "amount": 200_001,
                "notes": "DEP-NOCHAT",
                "status": "Pending",
                "balance_before": 1_000_000,
            }
        )
        self.provider.balance_value = 1_200_001

        self.click("/ceksaldo DEP-NOCHAT", chat_id=CHAT_ID + 5)

        self.assertIn("<b>Saldo Berhasil Ditambahkan</b>", self.last_text())
        self.assertEqual("Sukses", self.store.find_deposit("DEP-NOCHAT")["status"])

    def test_confirmation_requires_ticket_argument(self) -> None:
        self.click("/ceksaldo")

        self.assertIn("Format: /ceksaldo", self.last_text())

    def test_rebase_only_touches_same_chat_pending_tickets(self) -> None:
        first_ticket = self.start_flow()
        other_chat_ticket = self.start_flow()
        other_ticket = self.store.find_deposit(other_chat_ticket)
        other_ticket["chat_id"] = CHAT_ID + 9
        self.store.save_deposit(other_ticket)

        self.credit(first_ticket)
        self.click(f"/ceksaldo {first_ticket}")

        self.assertEqual(
            1_000_000, self.store.find_deposit(other_chat_ticket)["balance_before"]
        )

    def test_confirmed_status_survives_store_recreation(self) -> None:
        ticket_no = self.start_flow()
        self.credit(ticket_no)
        self.click(f"/ceksaldo {ticket_no}")

        reopened = SQLiteOrderStore(self.store_path)
        self.addCleanup(reopened.close)

        ticket = reopened.find_deposit(ticket_no)
        self.assertEqual("Sukses", ticket["status"])
        self.assertEqual(1_200_001, ticket["balance_after"])


if __name__ == "__main__":
    unittest.main()
