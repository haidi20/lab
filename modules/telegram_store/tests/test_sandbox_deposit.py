from __future__ import annotations

import unittest

from modules.telegram_store.bot import TelegramStoreBot
from modules.telegram_store.service import TelegramStoreService
from modules.telegram_store.tests.helpers import ScriptedProvider, product

CHAT_ID = 950_001


class SandboxProvider(ScriptedProvider):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.deposit_requests: list[tuple[int, str, str]] = []
        self.balance_error: Exception | None = None

    def balance(self) -> int:
        if self.balance_error is not None:
            raise self.balance_error
        return self.balance_value

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        self.deposit_requests.append((amount, bank, owner_name))
        return {
            'rc': '00',
            'bank': bank,
            'payment_method': 'Virtual Account',
            'account_no': '8808 1234 5678',
            'amount': amount,
            'notes': 'DEP-SANDBOX-TEST',
        }


class SandboxDepositTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = SandboxProvider([[product('tsel10', 'Telkomsel 10.000')]], balance=250_000)
        self.sent: list[tuple[str, dict[str, object] | None]] = []
        service = TelegramStoreService(self.provider)
        self.bot = TelegramStoreBot(
            token='sandbox-token',
            service=service,
            send_message=lambda chat_id, text, reply_markup=None: self.sent.append((text, reply_markup)),
            answer_callback_query=lambda callback_query_id: None,
            mode='sandbox',
        )

    def send(self, text: str) -> None:
        self.bot.handle_update({'message': {'chat': {'id': CHAT_ID}, 'text': text}})

    def click(self, data: str) -> None:
        self.bot.handle_update({'callback_query': {'id': 'cb-1', 'data': data, 'message': {'chat': {'id': CHAT_ID}}}})

    def callbacks(self) -> list[str]:
        markup = self.sent[-1][1] or {}
        return [str(button['callback_data']) for row in markup.get('inline_keyboard', []) for button in row]

    def test_saldo_menu_available_in_sandbox_mode(self) -> None:
        self.send('/saldo')
        text = self.sent[-1][0]
        self.assertIn('<b>Tambah Saldo</b>', text)
        self.assertIn('Mode: <b>Sandbox</b>', text)
        self.assertIn('Saldo saat ini: <code>Rp 250.000</code>', text)
        self.assertIn('/isidaldo 200000', self.callbacks())
        self.assertIn('/nominal', self.callbacks())

    def test_saldo_menu_still_available_when_balance_check_fails(self) -> None:
        self.provider.balance_error = RuntimeError('cek saldo sandbox tidak tersedia')
        self.send('/saldo')
        text = self.sent[-1][0]
        self.assertIn('<b>Tambah Saldo</b>', text)
        self.assertIn('Saldo saat ini: <b>tidak tersedia</b>', text)
        self.assertNotIn('tidak tersedia', text.split('Pilih nominal deposit')[0].replace('Saldo saat ini: <b>tidak tersedia</b>', ''))
        self.assertIn('/isidaldo 200000', self.callbacks())

    def test_sandbox_bank_choices_are_personal_banks_only(self) -> None:
        self.send('/saldo')
        self.click('/isidaldo 200000')
        markup = self.sent[-1][1] or {}
        labels = [str(button['text']) for row in markup['inline_keyboard'] for button in row]
        self.assertEqual(['Flip', 'ShopeePay'], labels)

    def test_sandbox_deposit_creates_ticket_end_to_end(self) -> None:
        self.send('/saldo')
        self.click('/isidaldo 200000')
        self.click('/bank 200000 Flip')
        self.send('Haidi')
        text = self.sent[-1][0]
        self.assertIn('<b>Tiket Deposit Dibuat</b>', text)
        self.assertIn('DEP-SANDBOX-TEST', text)
        self.assertEqual([(200_000, 'Flip', 'Haidi')], self.provider.deposit_requests)


if __name__ == "__main__":
    unittest.main()
