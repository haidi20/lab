from __future__ import annotations

import argparse
import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..bot import TelegramStoreBot
from ..service import TelegramStoreService
from ..store import SQLiteOrderStore

CHAT_ID = 990_777

@dataclass
class TranscriptStep:
    stage: str
    text: str
    markup: dict[str, object] = field(default_factory=dict)

    @property
    def labels(self) -> list[str]:
        return [
            str(button.get("text", ""))
            for row in self.markup.get("inline_keyboard", [])
            for button in row
        ]

    @property
    def callbacks(self) -> list[str]:
        return [
            str(button.get("callback_data", ""))
            for row in self.markup.get("inline_keyboard", [])
            for button in row
        ]

class SimulationProvider:
    """Deterministic sandbox provider; balance only grows when told to."""

    def __init__(self, balance: int = 0) -> None:
        self.balance_value = balance
        self.deposits: list[tuple[int, str, str]] = []
        self.orders: list[dict[str, object]] = []
        self._notes = 0

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def balance(self) -> int:
        return self.balance_value

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        products = [
            {
                "buyer_sku_code": "tsel10",
                "product_name": "Telkomsel 10.000",
                "category": "Pulsa",
                "brand": "TELKOMSEL",
                "seller_name": "Digiflazz",
                "price": 9_500,
                "buyer_product_status": True,
                "seller_product_status": True,
            }
        ]
        return products if not code else [p for p in products if p["buyer_sku_code"] == code]

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.deposits.append((amount, bank, owner_name))
        self._notes += 1
        return {
            "rc": "00",
            "bank": bank,
            "payment_method": "Virtual Account",
            "account_no": "8808 1234 5678",
            "amount": amount,
            "notes": f"DEP-SIM-{self._notes}",
        }

    def create_transaction(
        self,
        buyer_sku_code: str,
        customer_no: str,
        ref_id: str,
        testing: bool = False,
    ) -> dict[str, object]:
        self.orders.append(
            {
                "sku": buyer_sku_code,
                "customer_no": customer_no,
                "ref_id": ref_id,
                "testing": testing,
            }
        )
        return {"price": 10_000, "status": "Pending", "message": "Pesanan diterima"}

    def transaction_status(
        self, buyer_sku_code: str, customer_no: str, ref_id: str
    ) -> dict[str, object]:
        return {"status": "Sukses", "message": "Transaksi berhasil"}

class _Capture:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []

    def send_message(
        self, chat_id: int, text: str, reply_markup: dict[str, object] | None = None
    ) -> None:
        self.sent.append((chat_id, text, reply_markup))

    def answer_callback_query(self, callback_query_id: str) -> None:
        pass

    def step(self, stage: str) -> TranscriptStep:
        _, text, markup = self.sent[-1]
        return TranscriptStep(stage, text, markup or {})

def _click(driver: Any, data: str) -> None:
    driver.bot.handle_update(
        {
            "callback_query": {
                "id": f"cb-{len(driver.capture.sent)}",
                "data": data,
                "message": {"message_id": 1, "chat": {"id": driver.chat_id}},
            }
        }
    )

def _send(driver: Any, text: str) -> None:
    driver.bot.handle_update(
        {"message": {"chat": {"id": driver.chat_id}, "text": text}}
    )

class _Driver:
    def __init__(self, provider: SimulationProvider) -> None:
        self.provider = provider
        self.chat_id = CHAT_ID
        self._temporary = tempfile.TemporaryDirectory()
        self.store = SQLiteOrderStore(Path(self._temporary.name) / "store.sqlite3")
        self.service = TelegramStoreService(provider, orders=self.store)
        self.service.testing = True
        self.capture = _Capture()
        self.bot = TelegramStoreBot(
            token="simulation-token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=self.capture.send_message,
            answer_callback_query=self.capture.answer_callback_query,
            update_offset_store=self.store,
            mode="sandbox",
        )

    def close(self) -> None:
        self.store.close()
        self._temporary.cleanup()

def run_simulation(
    *, start_balance: int = 0, topup_amount: int = 200_000, credit: bool = True
) -> list[TranscriptStep]:
    """Walk the real bot handlers and return the visible transcript.

    The provider is deterministic, so the run is safe: no Telegram traffic and
    no real money. `credit=True` simulates the sandbox balance arriving before
    the second "Cek Saldo Masuk" tap.
    """
    provider = SimulationProvider(balance=start_balance)
    driver = _Driver(provider)
    steps: list[TranscriptStep] = []
    try:
        _click(driver, "/start")
        steps.append(driver.capture.step("start"))

        _click(driver, "/tambahsaldo")
        steps.append(driver.capture.step("tambahsaldo"))

        _click(driver, f"/isidaldo {topup_amount}")
        steps.append(driver.capture.step("nominal"))

        _click(driver, f"/bank {topup_amount} Flip")
        steps.append(driver.capture.step("bank"))

        _send(driver, "Haidi")
        ticket = driver.capture.step("ticket")
        match = re.search(r"Berita transfer: <code>(.*?)</code>", ticket.text)
        if match is None:
            raise RuntimeError("Tiket deposit tidak memuat nomor referensi.")
        ticket_no = match.group(1)
        steps.append(ticket)

        _click(driver, f"/ceksaldo {ticket_no}")
        steps.append(driver.capture.step("check-pending"))

        if credit:
            provider.balance_value += topup_amount
        _click(driver, f"/ceksaldo {ticket_no}")
        steps.append(driver.capture.step("check-success"))

        _click(driver, "/start")
        steps.append(driver.capture.step("start-after"))
    finally:
        driver.close()
    return steps

def _as_dict(step: TranscriptStep) -> dict[str, object]:
    return {"stage": step.stage, "text": step.text, "labels": step.labels}

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Simulasi alur tambah saldo (deterministik, tanpa jaringan)"
    )
    parser.add_argument("--start-balance", type=int, default=0)
    parser.add_argument("--topup-amount", type=int, default=200_000)
    parser.add_argument("--no-credit", action="store_true", help="Jangan simulasikan dana masuk")
    parser.add_argument("--json", action="store_true", help="Cetak transkrip JSON")
    args = parser.parse_args(argv)
    transcript = run_simulation(
        start_balance=args.start_balance,
        topup_amount=args.topup_amount,
        credit=not args.no_credit,
    )
    if args.json:
        print(json.dumps([_as_dict(step) for step in transcript], indent=2, ensure_ascii=False))
        return 0
    for step in transcript:
        print(f"=== {step.stage} ===")
        print(step.text)
        if step.labels:
            print("tombol:", " | ".join(step.labels))
        print()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
