from __future__ import annotations

import html
import inspect
import json
import logging
import os
import re
import sqlite3
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable
from typing import Any

from .client import ApiError

from .service import TelegramStoreService
from .hermes_status import HermesStatusProvider
from .hermes_chat import HermesChatClient
from .runtime import code_stale, reload_requested

# Live reload: when the supervisor is running, the bot exits as soon as
# the package fingerprint changes so the new code is loaded instead of
# serving an outdated menu from memory.

# The Telegram command list is intentionally minimal. Everything the user
# needs starts from /start: saldo, product choices, and top-up.
# Satu sumber label untuk semua tombol tambah saldo. Spasi di antara
# kata "Tambah" dan "Saldo" adalah bagian dari kontrak UI, jadi label
# tidak boleh ditulis tanpa spasi. Callback tetap "/tambahsaldo".
TOPUP_MENU_LABEL = "Tambah Saldo"
TOPUP_AGAIN_LABEL = "Tambah Saldo Lagi"
TOPUP_COMMAND_DESCRIPTION = "Tambah saldo"

BOT_COMMANDS = [
    {"command": "start", "description": "Mulai bot"},
    {"command": "produk", "description": "Daftar produk"},
    {"command": "tambahsaldo", "description": TOPUP_COMMAND_DESCRIPTION},
]

MENU_KEYBOARD = {
    "inline_keyboard": [
        [{"text": "Daftar Produk", "callback_data": "/produk"}],
        [{"text": TOPUP_MENU_LABEL, "callback_data": "/tambahsaldo"}],
    ],
}

def menu_keyboard(locked_mode: bool = False) -> dict[str, object]:
    """Current inline menu.

    Kept with the old signature so callers (and tests) do not need to know
    that mode switching is no longer exposed as a menu entry.
    """
    return MENU_KEYBOARD

def bot_commands(locked_mode: bool = False) -> list[dict[str, str]]:
    """Slash commands registered with Telegram."""
    return list(BOT_COMMANDS)


def load_env_file(path: str | Path = ".env", override: bool = False) -> None:
    """Load .env values.

    ``override=True`` makes the file authoritative, which matters after an
    operator switches mode: a stale ``DIGIFLAZZ_TESTING`` inherited from the
    supervisor process must not silently win over the edited file.
    """
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if override:
            os.environ[key.strip()] = value.strip()
        else:
            os.environ.setdefault(key.strip(), value.strip())

_TRAILING_NOMINAL = re.compile(r"\s(\d{1,3}(?:\.\d{3})+)$")
PRODUCT_LABEL_LIMIT = 24

def compact_product_name(name: str) -> str:
    """Tulis nominal di akhir nama produk sebagai ``K``/``JT``.

    Nama produk Digiflazz biasanya berakhir dengan nominal rupiah, misalnya
    ``PLN 20.000``. Kalau nominal itu dibiarkan, pengguna melihat dua angka
    uang pada satu produk: nominal di nama dan harga jual asli. Hanya nominal
    di akhir nama yang dipadatkan, jadi ukuran data seperti ``2.5 GB`` atau
    angka di tengah nama tidak ikut berubah.
    """
    text = str(name).strip()
    match = _TRAILING_NOMINAL.search(text)
    if not match:
        return text
    nominal = int(match.group(1).replace(".", ""))
    if nominal >= 1_000_000 and nominal % 1_000_000 == 0:
        suffix = f"{nominal // 1_000_000}JT"
    elif nominal >= 1_000 and nominal % 1_000 == 0:
        suffix = f"{nominal // 1_000}K"
    else:
        return text
    return f"{text[: match.start()]} {suffix}"

def product_button_label(item: dict[str, object]) -> str:
    """Label tombol produk: nama ringkas, tanpa ``Rp``, maksimal 24 karakter."""
    label = compact_product_name(str(item.get("product_name", "") or ""))
    label = " ".join(label.replace("Rp", "").replace("rp", "").split())
    if not label:
        label = str(item.get("buyer_sku_code", ""))[:PRODUCT_LABEL_LIMIT]
    if len(label) > PRODUCT_LABEL_LIMIT:
        label = label[: PRODUCT_LABEL_LIMIT - 1].rstrip() + "\u2026"
    return label

def product_display_name(value: object) -> str:
    """Nama produk untuk teks pesan: sudah di-escape dan nominalnya ringkas."""
    return html.escape(compact_product_name(str(value or "")))

def product_button_labels(products: list[dict[str, object]]) -> list[str]:
    """Label tombol unik untuk satu layar; nama panjang bisa saling menimpa."""
    labels: list[str] = []
    used: set[str] = set()
    for item in products:
        label = product_button_label(item)
        if label in used:
            code = re.sub(r"[^A-Za-z0-9]", "", str(item.get("buyer_sku_code", "")))
            size = 3
            while label in used and size <= len(code):
                tag = code[-size:].upper()
                room = PRODUCT_LABEL_LIMIT - len(tag) - 1
                base = label[:room].rstrip(" \u2026")
                label = f"{base} {tag}"
                size += 1
        used.add(label)
        labels.append(label)
    return labels


PRODUCT_PAGE_SIZE = 8

def product_page_count(total: int) -> int:
    """Jumlah halaman daftar produk; katalog kosong tetap satu halaman."""
    return max(1, -(-int(total) // PRODUCT_PAGE_SIZE))

def clamp_page(page: int, total: int) -> int:
    return min(max(1, int(page)), product_page_count(total))

def format_product_list(
    products: list[dict[str, object]], page: int = 1
) -> str:
    """Satu halaman daftar produk: nomor global, nama ringkas, harga jual."""
    pages = product_page_count(len(products))
    current = clamp_page(page, len(products))
    start = (current - 1) * PRODUCT_PAGE_SIZE
    window = products[start : start + PRODUCT_PAGE_SIZE]
    lines = ["<b>Daftar Produk</b>", f"Halaman {current}/{pages}", ""]
    for offset, item in enumerate(window, start=start + 1):
        price = int(item.get("sale_price", item.get("price", 0)) or 0)
        lines.extend(
            [
                f"{offset}. <b>{html.escape(compact_product_name(str(item['product_name'])))}</b>",
                f"   {TelegramStoreService.format_rupiah(price)}",
                "",
            ]
        )
    lines.append("Pilih produk pada tombol di bawah.")
    return "\n".join(lines)

def product_page_keyboard(
    products: list[dict[str, object]], page: int = 1
) -> dict[str, object]:
    """Tombol produk satu halaman plus navigasi halaman, semuanya inline."""
    pages = product_page_count(len(products))
    current = clamp_page(page, len(products))
    start = (current - 1) * PRODUCT_PAGE_SIZE
    window = products[start : start + PRODUCT_PAGE_SIZE]
    labels = product_button_labels(window)
    rows: list[list[dict[str, str]]] = []
    row: list[dict[str, str]] = []
    for offset, label in enumerate(labels, start=start + 1):
        row.append({"text": label, "callback_data": f"v1:item:{offset}"})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav: list[dict[str, str]] = []
    if current > 1:
        nav.append({"text": "\u2039 Sebelumnya", "callback_data": f"v1:page:{current - 1}"})
    if current < pages:
        nav.append({"text": "\u203a Berikutnya", "callback_data": f"v1:page:{current + 1}"})
    if nav:
        rows.append(nav)
    rows.append(
        [
            {"text": "Menu Utama", "callback_data": "/start"},
            {"text": TOPUP_MENU_LABEL, "callback_data": "/tambahsaldo"},
        ]
    )
    return {"inline_keyboard": rows}
def format_start_dashboard(
    balance: int | None,
    products: list[dict[str, object]],
    bot_username: str = "",
    error: str | None = None,
    limit: int = 3,
) -> str:
    """Render the /start dashboard: saldo first, then a few quick products."""
    lines = []
    if bot_username:
        lines.append(f"Selamat datang di {html.escape(bot_username)}.")
    else:
        lines.append("Selamat datang.")
    lines.extend(["", "<b>Saldo</b>", format_balance(balance), "", "<b>Pilih Produk</b>"])
    if products:
        for index, item in enumerate(products[:limit], start=1):
            price = int(item.get("sale_price", item.get("price", 0)) or 0)
            lines.extend(
                [
                    f"{index}. <b>{html.escape(compact_product_name(str(item.get('product_name', ''))))}</b>",
                    f"   {TelegramStoreService.format_rupiah(price)}",
                ]
            )
        remaining = len(products) - min(len(products), limit)
        if remaining > 0:
            lines.extend(
                ["", f"Masih ada {remaining} produk lain di daftar lengkap."]
            )
        lines.extend(["", "Ketuk produk untuk melihat harga dan membelinya."])
    elif error:
        lines.extend(["", f"Daftar produk gagal dimuat: {html.escape(error)}"])
    else:
        lines.extend(["", "Belum ada produk yang bisa ditampilkan."])
    return "\n".join(lines)

DASHBOARD_PRODUCT_LIMIT = 3
CATALOG_FETCH_LIMIT = 5_000

def start_dashboard_keyboard(
    products: list[dict[str, object]], total: int | None = None
) -> dict[str, object]:
    """Tiga produk cepat plus jalan ke seluruh katalog dan tambah saldo."""
    quick = products[:DASHBOARD_PRODUCT_LIMIT]
    labels = product_button_labels(quick)
    rows: list[list[dict[str, str]]] = []
    row: list[dict[str, str]] = []
    for index, label in enumerate(labels, start=1):
        row.append({"text": label, "callback_data": f"v1:item:{index}"})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    count = len(products) if total is None else int(total)
    rows.append(
        [
            {"text": "Daftar Produk", "callback_data": "/produk"},
            {"text": TOPUP_MENU_LABEL, "callback_data": "/tambahsaldo"},
        ]
    )
    return {"inline_keyboard": rows}

def product_priority(item: dict[str, object]) -> tuple[int, str]:
    parts: list[str] = []
    for key in ("product_name", "category", "brand", "buyer_sku_code"):
        parts.append(str(item.get(key, "")).lower())
    haystack = " ".join(parts)
    if "pln" in haystack:
        return (0, str(item.get("product_name", "")).lower())
    if "pdam" in haystack or " air " in f" {haystack} ":
        return (1, str(item.get("product_name", "")).lower())
    if str(item.get("brand", "")).lower() == "telkomsel":
        return (2, str(item.get("product_name", "")).lower())
    return (3, str(item.get("product_name", "")).lower())

def product_keypad(products: list[dict[str, object]]) -> dict[str, object]:
    rows: list[list[dict[str, str]]] = []
    row: list[dict[str, str]] = []
    for index in range(1, len(products) + 1):
        row.append({"text": str(index)})
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": "Sembunyikan"}])
    return {"keyboard": rows, "resize_keyboard": True}
DEPOSIT_NOMINALS = (200_000, 500_000, 1_000_000, 2_000_000)
DEPOSIT_STEP_TOTAL = 4
PRODUCTION_BANKS = ("BCA", "MANDIRI", "BRI", "BNI", "Flip", "ShopeePay")
SANDBOX_BANKS = ("Flip", "ShopeePay")
TELEGRAM_MESSAGE_LIMIT = 4096

SANDBOX_LABEL = "\U0001f9ea MODE SANDBOX"
SANDBOX_SHORT_DESCRIPTION = (
    "\U0001f9ea MODE SANDBOX - transaksi uji coba, tidak memakai dana nyata."
)
SANDBOX_DESCRIPTION = (
    "\U0001f9ea MODE SANDBOX\n\n"
    "Bot ini sedang berjalan di mode sandbox Digiflazz. "
    "Semua transaksi ditandai testing dan tidak memakai dana production."
)
PRODUCTION_SHORT_DESCRIPTION = "Toko digital Digiflazz: produk, saldo, dan status transaksi."
PRODUCTION_DESCRIPTION = (
    "Bot toko digital Digiflazz untuk membeli produk dan menambah saldo.\n\nGunakan /start untuk membuka menu."
)


def split_message(text: str, limit: int = TELEGRAM_MESSAGE_LIMIT) -> list[str]:
    """Split text into Telegram-sized parts without losing any characters.

    Normal lines stay separated by the original newline, while a line that is
    longer than the limit is cut into consecutive chunks. The caller can send
    each returned part as its own message.
    """
    if limit <= 0:
        raise ValueError("limit harus lebih besar dari 0")
    if not text:
        return [""]
    parts: list[str] = []
    current = ""
    for line in text.split("\n"):
        if len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            for start in range(0, len(line), limit):
                parts.append(line[start : start + limit])
            continue
        candidate = line if not current else f"{current}\n{line}"
        if len(candidate) <= limit:
            current = candidate
        else:
            parts.append(current)
            current = line
    if current:
        parts.append(current)
    return parts


def normalize_bank(raw: str, mode: str = "prod") -> str | None:
    """Return the canonical bank name, or None when it is not offered in this mode."""
    allowed = SANDBOX_BANKS if mode == "sandbox" else PRODUCTION_BANKS
    text = str(raw or "").strip()
    for bank in allowed:
        if text.lower() == bank.lower():
            return bank
    return None


def format_balance(balance: int | None) -> str:
    if balance is None:
        return "<b>tidak tersedia</b>"
    return f"<code>{TelegramStoreService.format_rupiah(balance)}</code>"

def deposit_progress(step: int, label: str) -> str:
    """Indikator posisi langkah Tambah Saldo, selalu dari empat langkah."""
    current = max(1, min(int(step), DEPOSIT_STEP_TOTAL))
    return f"Langkah {current} dari {DEPOSIT_STEP_TOTAL} · {label}"

def format_deposit_menu(
    balance: int | None, mode: str = "prod", step: int = 2
) -> str:
    mode_label = "Production" if mode == "prod" else "Sandbox"
    nominal_lines = "\n".join(
        f"• Rp {nominal:,.0f}".replace(",", ".")
        for nominal in DEPOSIT_NOMINALS
    )
    return (
        f"<b>Tambah Saldo</b> ({step}/{DEPOSIT_STEP_TOTAL})\n\n"
        f"Mode: <b>{mode_label}</b>\n"
        f"Saldo saat ini: {format_balance(balance)}\n\n"
        "Pilih nominal deposit:\n"
        f"{nominal_lines}\n\n"
        "Minimal deposit Digiflazz adalah Rp 200.000."
    )

def format_deposit_instruction(amount: int) -> str:
    return (
        f"<b>Deposit {TelegramStoreService.format_rupiah(amount)}</b>\n"
        f"Langkah 3 dari {DEPOSIT_STEP_TOTAL}\n\n"
        "Kirim format berikut:\n"
        f"<code>/isidaldo {amount} BCA Nama Pemilik Rekening</code>\n\n"
        "Bank yang didukung:\n"
        "• Perorangan: <code>Flip</code>, <code>ShopeePay</code>\n"
        "• Perusahaan: <code>BCA</code>, <code>MANDIRI</code>, <code>BRI</code>, <code>BNI</code>"
    )

def bank_keyboard(amount: int, mode: str) -> dict[str, object]:
    banks = SANDBOX_BANKS if mode == "sandbox" else PRODUCTION_BANKS
    return {
        "inline_keyboard": [
            [{"text": bank, "callback_data": f"/bank {amount} {bank}"}]
            for bank in banks
        ]
    }

def format_bank_menu(amount: int) -> str:
    """Layar pilih bank: posisi langkah tiga dan nominal yang akan ditransfer."""
    return (
        "<b>Pilih Bank</b>\n"
        f"Langkah 3 dari {DEPOSIT_STEP_TOTAL}\n\n"
        f"Deposit: <b>{TelegramStoreService.format_rupiah(amount)}</b>"
    )

def format_deposit_ticket(deposit: dict[str, object], amount: int) -> str:
    final_amount = int(deposit.get("amount", amount))
    account_no = re.sub(r"[\s-]", "", str(deposit.get("account_no", "")))
    return (
        f"<b>Tiket Deposit Dibuat</b>\n"
        f"Langkah {DEPOSIT_STEP_TOTAL} dari {DEPOSIT_STEP_TOTAL}\n\n"
        f"Metode: <b>{deposit.get('payment_method', '-')}</b>\n"
        f"Bank: <code>{deposit.get('bank', '-')}</code>\n"
        f"Nomor: <code>{account_no or '-'}</code>\n"
        f"Nominal transfer: <code>{TelegramStoreService.format_rupiah(final_amount)}</code>\n"
        f"Berita transfer: <code>{deposit.get('notes', '-')}</code>\n\n"
        "Transfer tepat sesuai nominal dan isi berita transfer di atas."
    )


def deposit_ticket_keyboard(ticket_no: str) -> dict[str, object]:
    """Retry the balance check, or leave the flow without losing the ticket."""
    return {
        "inline_keyboard": [
            [{"text": "Cek Saldo Masuk", "callback_data": f"/ceksaldo {ticket_no}"}],
            [{"text": "Menu Utama", "callback_data": "/start"}],
        ]
    }


def deposit_success_keyboard() -> dict[str, object]:
    """Next actions after a confirmed top-up, including a way back home."""
    return {
        "inline_keyboard": [
            [
                {"text": "Daftar Produk", "callback_data": "/produk"},
                {"text": TOPUP_AGAIN_LABEL, "callback_data": "/tambahsaldo"},
            ],
            [{"text": "Menu Utama", "callback_data": "/start"}],
        ]
    }


def recovery_keyboard(retry: str = "/produk") -> dict[str, object]:
    """Every failure screen keeps a retry and a way back to the menu."""
    rows: list[list[dict[str, str]]] = []
    if retry:
        rows.append([{"text": "Coba Lagi", "callback_data": retry}])
    rows.append([{"text": "Menu Utama", "callback_data": "/start"}])
    return {"inline_keyboard": rows}

def product_detail_text(item: dict[str, object]) -> str:
    """Detail produk dengan tepat satu angka rupiah: harga jual."""
    price = int(item.get("sale_price", item.get("price", 0)) or 0)
    lines = [
        f"<b>{html.escape(compact_product_name(str(item.get('product_name', ''))))}</b>",
        "Produk dipilih.",
    ]
    sku = str(item.get("buyer_sku_code", "") or "")
    if sku:
        lines.append(f"SKU: <code>{html.escape(sku)}</code>")
    lines.extend(
        [
            "",
            f"Harga jual: <b>{TelegramStoreService.format_rupiah(price)}</b>",
            "",
            "Kirim nomor tujuan sekarang.",
        ]
    )
    return "\n".join(lines)

def product_page_for_index(index: int) -> int:
    """Halaman yang memuat nomor produk global (1-based)."""
    return (max(1, int(index)) - 1) // PRODUCT_PAGE_SIZE + 1

def selected_product_keyboard(index: int) -> dict[str, object]:
    """Layar setelah produk dipilih: kembali ke halaman asalnya atau batal."""
    page = product_page_for_index(index)
    return {
        "inline_keyboard": [
            [
                {"text": "\u2039 Kembali ke daftar", "callback_data": f"v1:page:{page}"},
                {"text": "Batalkan pilihan", "callback_data": "v1:cancel"},
            ]
        ]
    }

def selected_product_text(item: dict[str, object]) -> str:
    """Konfirmasi pilihan: nama ringkas dan satu harga jual."""
    price = int(item.get("sale_price", item.get("price", 0)) or 0)
    name = html.escape(compact_product_name(str(item.get("product_name", ""))))
    lines = [f"Produk dipilih: <b>{name}</b>"]
    sku = str(item.get("buyer_sku_code", "") or "")
    if sku:
        lines.append(f"SKU: <code>{html.escape(sku)}</code>")
    lines.extend(
        [
            f"Harga: <code>{TelegramStoreService.format_rupiah(price)}</code>",
            "",
            "Kirim nomor tujuan sekarang.",
        ]
    )
    return "\n".join(lines)

def format_customer_no(value: object) -> str:
    """Kelompokkan nomor tujuan per empat digit supaya salah ketik terlihat."""
    digits = "".join(character for character in str(value or "") if character.isdigit())
    return " ".join(
        digits[index : index + 4] for index in range(0, len(digits), 4)
    )

def review_order_text(item: dict[str, object], customer_no: object) -> str:
    """Layar review: tepat satu angka rupiah, sama dengan harga di detail."""
    price = int(item.get("sale_price", item.get("price", 0)) or 0)
    name = html.escape(compact_product_name(str(item.get("product_name", ""))))
    number = html.escape(format_customer_no(customer_no))
    return "\n".join(
        [
            "<b>Konfirmasi pesanan</b>",
            "",
            f"Produk: <b>{name}</b>",
            f"Nomor tujuan: <code>{number}</code>",
            f"Total: <code>{TelegramStoreService.format_rupiah(price)}</code>",
            "",
            "Periksa nomor tujuan. Saldo baru terpotong setelah tombol bayar ditekan.",
        ]
    )

def review_order_keyboard() -> dict[str, object]:
    """Aksi review: bayar, ubah nomor, atau batalkan."""
    return {
        "inline_keyboard": [
            [{"text": "\u2705 Bayar sekarang", "callback_data": "v1:pay"}],
            [{"text": "\u270f\ufe0f Ubah nomor", "callback_data": "v1:edit"}],
            [{"text": "\u274c Batalkan", "callback_data": "v1:cancel"}],
        ]
    }

def order_result_keyboard(invoice: str) -> dict[str, object]:
    """Layar hasil pesanan: selalu ada tombol keluar."""
    return {
        "inline_keyboard": [
            [{"text": "\U0001f504 Segarkan status", "callback_data": f"/status {invoice}"}],
            [
                {"text": "Beli lagi", "callback_data": "/produk"},
                {"text": "Menu Utama", "callback_data": "/start"},
            ],
        ]
    }


def order_status_stage(status: object, message: object = "") -> str:
    """Satu label tahap untuk tiap status provider."""
    normalized = str(status or "Pending").strip().lower()
    if normalized == "sukses":
        return "\u2705 Berhasil"
    if normalized == "gagal":
        detail = str(message or "").strip()
        return f"\u274c Gagal: {detail}" if detail else "\u274c Gagal"
    if normalized in {"diproses", "proses", "processing"}:
        return "\u23f3 Sedang diproses"
    return "\u23f3 Pesanan diterima"

def order_status_keyboard(invoice: str, status: object) -> dict[str, object]:
    """Tombol mengikuti tahap: segarkan, beli lagi, atau minta bantuan admin."""
    normalized = str(status or "Pending").strip().lower()
    refresh = [{"text": "\U0001f504 Segarkan status", "callback_data": f"/status {invoice}"}]
    if normalized == "sukses":
        return {
            "inline_keyboard": [
                refresh,
                [
                    {"text": "Beli lagi", "callback_data": "/produk"},
                    {"text": "Menu Utama", "callback_data": "/start"},
                ]
            ]
        }
    if normalized == "gagal":
        return {
            "inline_keyboard": [
                refresh,
                [
                    {"text": "Coba lagi", "callback_data": "/produk"},
                    {"text": "Hubungi admin", "callback_data": "v1:help"},
                ],
                [{"text": "Menu Utama", "callback_data": "/start"}],
            ]
        }
    return {
        "inline_keyboard": [
            refresh,
            [{"text": "Menu Utama", "callback_data": "/start"}],
        ]
    }

def status_screen_text(
    order: dict[str, object],
    balance: object,
    provider_error: object = None,
) -> str:
    """Layar status: tahap jelas di atas, detail invoice di bawah."""
    stage = order_status_stage(order.get("status"), order.get("message"))
    lines = [
        "<b>Status Transaksi</b>",
        "",
        f"<b>{stage}</b>",
        f"Saldo: {format_balance(balance)}",
        f"Invoice: <code>{order['invoice']}</code>",
        f"Status: <b>{order['status']}</b>"
        + (" (data lokal)" if provider_error else ""),
        f"Pesan: {html.escape(str(order.get('message', '')))}",
    ]
    if provider_error:
        lines.extend(
            [
                "",
                "<b>Cek status ke provider gagal</b>",
                html.escape(str(provider_error)),
            ]
        )
    return "\n".join(lines)


def _positional_arg_count(sender: Callable[..., object]) -> int:
    """How many positional arguments the injected sender accepts."""
    try:
        parameters = inspect.signature(sender).parameters.values()
    except (TypeError, ValueError):
        return 3
    if any(parameter.kind is inspect.Parameter.VAR_POSITIONAL for parameter in parameters):
        return 3
    return sum(
        1
        for parameter in parameters
        if parameter.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    )

class TelegramStoreBot:
    STATE_TTL_SECONDS = 1800
    DEPOSIT_IDEMPOTENCY_SECONDS = 120.0
    DEPOSIT_TTL_SECONDS = 24 * 60 * 60
    MAX_POLL_BACKOFF_SECONDS = 30.0
    MAX_RETRY_AFTER_SECONDS = 3600.0

    def safe_send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, object] | None = None,
    ) -> None:
        try:
            self.send_message(chat_id, text, reply_markup)
        except Exception as error:
            print(f"Telegram message failed: {error}", flush=True)

    def safe_answer_callback(self, callback_query_id: str) -> None:
        try:
            self.answer_callback_query(callback_query_id)
        except Exception as error:
            print(f"Telegram callback acknowledgement failed: {error}", flush=True)

    def _send_message_with_mode(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, object] | None = None,
    ) -> None:
        """Prefix every outgoing message with the sandbox label when active."""
        if getattr(self, "mode", "prod") == "sandbox":
            text = f"{SANDBOX_LABEL}\n\n{text}"
        if self._sender_positional_args >= 3:
            return self._raw_send_message(chat_id, text, reply_markup)
        return self._raw_send_message(chat_id, text)

    def set_bot_profile(self) -> None:
        """Expose the active mode in the Telegram bot profile."""
        if getattr(self, "mode", "prod") == "sandbox":
            short_description = SANDBOX_SHORT_DESCRIPTION
            description = SANDBOX_DESCRIPTION
        else:
            short_description = PRODUCTION_SHORT_DESCRIPTION
            description = PRODUCTION_DESCRIPTION
        for method, field, value in (
            ("setMyShortDescription", "short_description", short_description),
            ("setMyDescription", "description", description),
        ):
            try:
                self.api_call(method, {field: value})
            except Exception as error:
                print(f"Telegram {method} failed: {error}", flush=True)

    def __init__(
        self,
        token: str,
        service: TelegramStoreService,
        bot_username: str = "@hn_assistent_bot",
        send_message: Callable[..., None] | None = None,
        answer_callback_query: Callable[[str], None] | None = None,
        api_base_url: str = "https://api.telegram.org",
        hermes_status: HermesStatusProvider | None = None,
        hermes_chat: HermesChatClient | None = None,
        live_interval: float = 20.0,
        live_max_updates: int | None = None,
        live_duration_seconds: float = 60.0,
        mode: str = "prod",
        locked_mode: bool = False,
        deposit_owner_name: str = "",
        update_offset_store: Any | None = None,
        api_call: Callable[[str, dict[str, object]], dict[str, object]] | None = None,
        cleanup_legacy_pinned: bool = False,
    ) -> None:
        self.token = token
        self.service = service
        self.bot_username = bot_username
        self.api_base_url = api_base_url.rstrip("/")
        self._raw_send_message = send_message or self._send_message
        self._sender_positional_args = _positional_arg_count(self._raw_send_message)
        self.send_message = self._send_message_with_mode
        self.answer_callback_query = answer_callback_query or self._answer_callback_query
        self.api_call = api_call or self._api_call
        self.cleanup_legacy_pinned_enabled = cleanup_legacy_pinned
        self._pinned_cleanup_done: set[int] = set()
        self.hermes_status = hermes_status
        self.hermes_chat = hermes_chat
        self.live_interval = live_interval
        self.live_max_updates = live_max_updates
        self.live_duration_seconds = live_duration_seconds
        self._hermes_live: dict[int, threading.Event] = {}
        self._hermes_chat_busy: set[int] = set()
        self._hermes_chat_pending: dict[int, str] = {}
        self._hermes_chat_sessions: set[int] = set()
        self._selected_products: dict[int, dict[str, object]] = {}
        self._pending_orders: dict[int, dict[str, object]] = {}
        self._catalog_numbers: dict[int, list[dict[str, object]]] = {}
        self._deposit_amounts: dict[int, int] = {}
        self._deposit_banks: dict[int, tuple[int, str]] = {}
        self._deposit_ticket_cache: dict[
            int, tuple[tuple[int, str, str], int, str, float]
        ] = {}
        self._deposit_flow_ids: dict[int, int] = {}
        self._last_invoices: dict[int, str] = {}
        self._state_last_seen: dict[int, float] = {}
        self.deposit_owner_name = deposit_owner_name
        self.update_offset_store = update_offset_store
        self.sleep: Callable[[float], None] = time.sleep
        self.failure_counts: dict[str, int] = {}
        self._state_poll_counter = 0
        self._chat_locks: dict[int, threading.RLock] = {}
        self._chat_locks_lock = threading.Lock()
        self.mode = mode
        self.locked_mode = locked_mode
        self.service.testing = mode == "sandbox"

    def _send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, object] | None = None,
    ) -> None:
        parts = split_message(text)
        for index, part in enumerate(parts):
            payload_data: dict[str, object] = {
                "chat_id": chat_id,
                "text": part,
                "parse_mode": "HTML",
            }
            if reply_markup is not None and index == len(parts) - 1:
                payload_data["reply_markup"] = reply_markup
            request = self._send_telegram_payload("/sendMessage", payload_data)
            try:
                with urllib.request.urlopen(request, timeout=30):
                    pass
            except urllib.error.HTTPError:
                payload_data.pop("parse_mode", None)
                payload_data["text"] = re.sub(
                    r"<[^>]+>", "", str(payload_data.get("text", ""))
                )
                request = self._send_telegram_payload("/sendMessage", payload_data)
                with urllib.request.urlopen(request, timeout=30):
                    pass

    def _send_telegram_payload(self, method: str, payload_data: dict[str, object]) -> urllib.request.Request:
        payload = json.dumps(payload_data).encode("utf-8")
        return urllib.request.Request(
            f"{self.api_base_url}/bot{self.token}/{method.lstrip('/')}",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

    def _answer_callback_query(self, callback_query_id: str) -> None:
        payload = json.dumps({"callback_query_id": callback_query_id}).encode("utf-8")
        request = urllib.request.Request(
            f"{self.api_base_url}/bot{self.token}/answerCallbackQuery",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30):
            pass

    def _api_call(self, method: str, payload: dict[str, object]) -> dict[str, object]:
        request = urllib.request.Request(
            f"{self.api_base_url}/bot{self.token}/{method.lstrip('/')}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))

    LEGACY_BELI_PIN_PATTERN = re.compile(r"format:\s*/beli\b")

    @staticmethod
    def _pinned_has_beli_button(pinned: dict[str, object]) -> bool:
        markup = pinned.get("reply_markup")
        if not isinstance(markup, dict):
            return False
        rows = markup.get("inline_keyboard") or markup.get("keyboard") or []
        if not isinstance(rows, list):
            return False
        for row in rows:
            if not isinstance(row, list):
                continue
            for button in row:
                if not isinstance(button, dict):
                    continue
                label = f"{button.get('text', '')} {button.get('callback_data', '')}".lower()
                if "beli" in label:
                    return True
        return False

    def cleanup_legacy_beli_pin(self, chat_id: int) -> None:
        """Remove an outdated pinned purchase menu once per chat."""
        if not self.cleanup_legacy_pinned_enabled:
            return
        if chat_id in self._pinned_cleanup_done:
            return
        try:
            chat = self.api_call("getChat", {"chat_id": chat_id})
        except Exception as error:
            print(f"Legacy pinned lookup failed: {error}", flush=True)
            return
        self._pinned_cleanup_done.add(chat_id)
        try:
            pinned = (chat.get("result") or {}).get("pinned_message")
            if not isinstance(pinned, dict):
                return
            text = str(pinned.get("text") or pinned.get("caption") or "").strip().lower()
            if not (
                self.LEGACY_BELI_PIN_PATTERN.search(text)
                or self._pinned_has_beli_button(pinned)
            ):
                return
            message_id = pinned.get("message_id")
            if message_id is not None:
                try:
                    self.api_call(
                        "deleteMessage",
                        {"chat_id": chat_id, "message_id": message_id},
                    )
                except Exception as error:
                    print(f"Legacy pinned delete failed: {error}", flush=True)
            self.api_call("unpinChatMessage", {"chat_id": chat_id})
            print(f"Legacy beli pinned menu cleared for chat {chat_id}", flush=True)
        except Exception as error:
            print(f"Legacy pinned cleanup failed: {error}", flush=True)

    def _state_store(self) -> Any | None:
        for candidate in (self.update_offset_store, self.service.orders):
            if candidate is not None and hasattr(candidate, "save_bot_state"):
                return candidate
        return None

    def _persist_state(self, chat_id: int, field: str) -> None:
        state_store = self._state_store()
        if state_store is None:
            return
        try:
            state_store.save_bot_state(f"{field}:{chat_id}", dict(self._session_state()[field]), self.STATE_TTL_SECONDS)
        except Exception as error:
            print(f"Bot state persistence failed: {error}", flush=True)

    def _drop_state(self, chat_id: int, field: str) -> None:
        state_store = self._state_store()
        if state_store is not None:
            try:
                state_store.delete_bot_state(f"{field}:{chat_id}")
            except Exception as error:
                print(f"Bot state deletion failed: {error}", flush=True)

    def _session_state(self) -> dict[str, dict[int, Any]]:
        return {
            "catalog": self._catalog_numbers,
            "selected": self._selected_products,
            "pending": self._pending_orders,
            "deposit_amounts": self._deposit_amounts,
            "deposit_banks": self._deposit_banks,
            "last_invoice": self._last_invoices,
        }

    def set_selected_product(self, chat_id: int, product: dict[str, object]) -> None:
        self._selected_products[chat_id] = dict(product)
        self._persist_state(chat_id, "selected")

    def clear_selected_product(self, chat_id: int) -> None:
        self._selected_products.pop(chat_id, None)
        self._drop_state(chat_id, "selected")

    def set_pending_order(
        self, chat_id: int, product: dict[str, object], customer_no: str
    ) -> None:
        self._pending_orders[chat_id] = {
            "product": dict(product),
            "customer_no": str(customer_no),
        }
        self._persist_state(chat_id, "pending")

    def clear_pending_order(self, chat_id: int) -> None:
        if self._pending_orders.pop(chat_id, None) is not None:
            self._drop_state(chat_id, "pending")

    def set_catalog(self, chat_id: int, products: list[dict[str, object]]) -> None:
        self._catalog_numbers[chat_id] = [dict(item) for item in products]
        self._persist_state(chat_id, "catalog")

    def set_deposit_bank(self, chat_id: int, amount: int, bank: str) -> None:
        self._deposit_banks[chat_id] = (int(amount), str(bank))
        self._persist_state(chat_id, "deposit_banks")

    def set_deposit_amount(self, chat_id: int, amount: int) -> None:
        self._deposit_amounts[chat_id] = int(amount)
        self._persist_state(chat_id, "deposit_amounts")

    def clear_deposit_bank(self, chat_id: int) -> None:
        """Drop a bank chosen for an older nominal so the user re-picks it."""
        self._deposit_ticket_cache.pop(chat_id, None)
        if self._deposit_banks.pop(chat_id, None) is not None:
            self._drop_state(chat_id, "deposit_banks")

    def _create_deposit_once(
        self,
        chat_id: int,
        amount: int,
        bank: str,
        owner_name: str,
    ) -> dict[str, object]:
        """Reuse a ticket created moments ago for the same request.

        Telegram can deliver the same inline button twice. The second tap
        must show the existing Virtual Account instead of opening another
        deposit ticket at Digiflazz.
        """
        signature = (int(amount), str(bank), str(owner_name))
        flow_id = self._deposit_flow_ids.get(chat_id, 0)
        cached = self._deposit_ticket_cache.get(chat_id)
        if cached is not None:
            cached_signature, cached_flow, ticket_no, created_at = cached
            fresh = time.monotonic() - created_at <= self.DEPOSIT_IDEMPOTENCY_SECONDS
            if fresh and cached_signature == signature and cached_flow == flow_id:
                find_deposit = getattr(self.service.orders, "find_deposit", None)
                if find_deposit is not None:
                    try:
                        ticket = find_deposit(ticket_no)
                    except KeyError:
                        ticket = None
                    if ticket is not None and ticket.get("status") == "Pending":
                        return ticket
        ticket = self.service.create_deposit(amount, bank, owner_name, chat_id=chat_id)
        self._deposit_ticket_cache[chat_id] = (
            signature,
            flow_id,
            str(ticket.get("notes", "")),
            time.monotonic(),
        )
        return ticket

    def _send_deposit_ticket(
        self,
        chat_id: int,
        amount: int,
        bank: str,
        owner_name: str,
    ) -> bool:
        """Create the ticket and always answer the chat, even when Digiflazz fails."""
        try:
            ticket = self._create_deposit_once(chat_id, amount, bank, owner_name)
        except Exception as error:
            detail = str(getattr(error, "reason", error))
            if "whitelist" in detail.lower() or "IP Anda tidak kami kenali" in detail:
                # Blocker ini bukan gangguan sementara; jangan suruh retry.
                footer = (
                    "Perbaiki whitelist IP di dashboard Digiflazz atau isi "
                    "DIGIFLAZZ_PROXY_URL, lalu buat tiket baru."
                )
            else:
                footer = "Silakan ulangi menu Tambah Saldo beberapa saat lagi."
            self.send_message(
                chat_id,
                "<b>Deposit gagal dibuat</b>\n\n"
                f"{detail}\n\n{footer}",
            )
            return False
        self.send_message(
            chat_id,
            format_deposit_ticket(ticket, amount),
            deposit_ticket_keyboard(str(ticket.get("notes", ""))),
        )
        return True

    def set_last_invoice(self, chat_id: int, invoice: str) -> None:
        self._last_invoices[chat_id] = str(invoice)
        self._persist_state(chat_id, "last_invoice")
    def show_product_keypad(self, chat_id: int) -> None:
        products = self._catalog_numbers.get(chat_id) or []
        if not products:
            self.send_message(chat_id, "Daftar produk belum dimuat. Ketik /produk dulu.")
            return
        self.clear_selected_product(chat_id)
        self.send_message(chat_id, "Pilih nomor produk:", product_keypad(products))
    def hide_product_keypad(self, chat_id: int) -> None:
        self.send_message(chat_id, "Keyboard angka disembunyikan.", {"remove_keyboard": True})
        self.send_message(
            chat_id,
            "Tekan tombol berikut untuk menampilkan lagi.",
            {"inline_keyboard": [[{"text": "Tampilkan angka", "callback_data": "/angka"}]]},
        )

    def _chat_lock(self, chat_id: int) -> threading.RLock:
        with self._chat_locks_lock:
            return self._chat_locks.setdefault(chat_id, threading.RLock())

    def _restore_state(self, chat_id: int) -> None:
        state_store = self._state_store()
        if state_store is None:
            return
        # Lists and tuples are serialized as JSON strings, while ints stay ints.
        restore = {
            "catalog": (self._catalog_numbers, list),
            "selected": (self._selected_products, dict),
            "pending": (self._pending_orders, dict),
            "deposit_amounts": (self._deposit_amounts, int),
            "deposit_banks": (self._deposit_banks, (list, tuple)),
            "last_invoice": (self._last_invoices, str),
        }
        for field, (target, expected_type) in restore.items():
            if chat_id in target:
                continue
            try:
                value = state_store.load_bot_state(f"{field}:{chat_id}")
            except Exception as error:
                print(f"Bot state restore failed: {error}", flush=True)
                continue
            if isinstance(value, dict) and str(chat_id) in value:
                value = value[str(chat_id)]
            if field in {"catalog", "selected", "pending"} and isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:
                    continue
            if not isinstance(value, expected_type):
                continue
            if field == "deposit_banks":
                if len(value) != 2:
                    continue
                try:
                    target[chat_id] = (int(value[0]), str(value[1]))
                except (TypeError, ValueError):
                    continue
            elif field == "deposit_amounts":
                target[chat_id] = int(value)
            elif field == "last_invoice":
                target[chat_id] = str(value)
            elif field == "catalog":
                target[chat_id] = [dict(item) for item in value if isinstance(item, dict)]
            elif field == "pending":
                product = value.get("product")
                customer_no = value.get("customer_no")
                if not isinstance(product, dict) or not product.get("buyer_sku_code"):
                    continue
                if not str(customer_no or "").strip():
                    continue
                target[chat_id] = {
                    "product": dict(product),
                    "customer_no": str(customer_no),
                }
            else:
                if not value.get("buyer_sku_code"):
                    continue
                target[chat_id] = dict(value)

    @staticmethod
    def is_plain_text(text: str) -> bool:
        stripped = text.strip()
        return bool(stripped) and not stripped.startswith("/")

    @staticmethod
    def _parse_deposit_amount(raw: str) -> int:
        """Parse a plain positive rupiah amount; reject signs, decimals, and text."""
        normalized = str(raw or "").strip().replace(".", "")
        if not normalized.isdigit():
            return 0
        try:
            return int(normalized)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _command(text: str) -> tuple[str, list[str]]:
        parts = text.strip().split()
        if not parts:
            return "", []
        return parts[0].split("@", 1)[0].lstrip("/").lower(), parts[1:]

    def send_start_dashboard(self, chat_id: int, notice: str = "") -> None:
        """One screen with saldo, product choices, and a top-up shortcut."""
        balance: int | None
        try:
            balance = self.service.digiflazz.balance()
        except Exception as error:
            print(f"Cek saldo gagal: {error}", flush=True)
            balance = None
        products: list[dict[str, object]] = []
        error_text: str | None = None
        try:
            products = sorted(
                self.service.list_products(limit=CATALOG_FETCH_LIMIT),
                key=product_priority,
            )
        except Exception as error:
            error_text = str(getattr(error, "reason", error))
        if products:
            self.clear_selected_product(chat_id)
            self.set_catalog(chat_id, products)
        text = format_start_dashboard(
            balance,
            products,
            bot_username=self.bot_username,
            error=error_text,
        )
        if notice:
            text = f"{notice}\n\n{text}"
        self.send_message(
            chat_id, text, start_dashboard_keyboard(products, total=len(products))
        )

    def handle_update(self, update: dict[str, object]) -> None:
        raw_id = update.get("update_id")
        if raw_id is None:
            self._dispatch_update(update)
            return
        try:
            update_id = int(raw_id)
        except (TypeError, ValueError):
            self._dispatch_update(update)
            return
        state_store = self._state_store()
        claim = getattr(state_store, "claim_update", None)
        release = getattr(state_store, "release_update", None)
        if claim is not None:
            try:
                if not claim(update_id):
                    print(f"Telegram duplicate update ignored: {update_id}", flush=True)
                    return
            except Exception as error:
                print(f"Telegram dedupe claim failed: {error}", flush=True)
        try:
            self._dispatch_update(update)
        except Exception:
            if release is not None:
                try:
                    release(update_id)
                except Exception as error:
                    print(f"Telegram dedupe release failed: {error}", flush=True)
            raise
        self._state_poll_counter += 1
        if self._state_poll_counter % 250 == 0 and state_store is not None:
            try:
                state_store.prune_processed_updates(5000)
                prune = getattr(state_store, "prune_expired_bot_state", None)
                if prune is not None:
                    prune()
            except Exception as error:
                print(f"Telegram dedupe prune failed: {error}", flush=True)

    def _dispatch_update(self, update: dict[str, object]) -> None:
        callback = update.get("callback_query")
        if isinstance(callback, dict):
            self._handle_callback(callback)
            return
        message = update.get("message")
        if not isinstance(message, dict):
            return
        chat = message.get("chat")
        text = message.get("text", "")
        if not isinstance(chat, dict) or not isinstance(text, str):
            return

        self._handle_text(int(chat.get("id", 0)), text)

    STALE_MENU_CALLBACKS = (
        "/beli",
        "/perintah",
        "/angka",
        "/cekstatus",
        "/mode",
        "/health",
        "/prod",
        "/sandbox",
    )

    def _markup_is_stale(self, markup: object) -> bool:
        """True when an inline menu still carries a button we removed."""
        if not isinstance(markup, dict):
            return False
        rows = markup.get("inline_keyboard")
        if not isinstance(rows, list):
            return False
        hidden = set(self.STALE_MENU_CALLBACKS)
        if self.locked_mode:
            # A menu rendered before the sandbox lock still offers Prod.
            hidden.add("/prod")
        for row in rows:
            if not isinstance(row, list):
                continue
            for button in row:
                if not isinstance(button, dict):
                    continue
                callback = str(button.get("callback_data", "")).split()
                command = callback[0].split("@", 1)[0].lower() if callback else ""
                if command in hidden:
                    return True
                label = str(button.get("text", "")).lower().split()
                if "beli" in label:
                    return True
        return False

    def _refresh_stale_menu(self, message: dict[str, object]) -> bool:
        """Rewrite the markup of an old menu message in place."""
        if not self._markup_is_stale(message.get("reply_markup")):
            return False
        chat = message.get("chat")
        chat_id = int(chat.get("id", 0)) if isinstance(chat, dict) else 0
        message_id = message.get("message_id")
        if not chat_id or message_id is None:
            return False
        try:
            self.api_call(
                "editMessageReplyMarkup",
                {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "reply_markup": menu_keyboard(self.locked_mode),
                },
            )
        except Exception as error:
            # A stale menu that cannot be edited must never block the new one.
            print(f"Stale menu refresh failed: {error}", flush=True)
        return True

    def _handle_callback(self, callback: dict[str, object]) -> None:
        data = callback.get("data")
        message = callback.get("message")
        # Ack first: the client stops its spinner immediately, and a slow
        # provider call can no longer look like a frozen bot.
        query_id = callback.get("id")
        if isinstance(query_id, str):
            self.safe_answer_callback(query_id)
        if isinstance(data, str) and isinstance(message, dict):
            chat = message.get("chat")
            if isinstance(chat, dict):
                chat_id = int(chat.get("id", 0))
                # Buttons from an old bot version keep living inside the chat
                # history. Replace their markup so the old menu cannot be
                # tapped again.
                refreshed = self._refresh_stale_menu(message)
                if refreshed:
                    self.send_start_dashboard(
                        chat_id,
                        notice=(
                            "<b>Menu bot sudah diperbarui</b>\n\n"
                            "Menu lama sudah dihapus. Silakan pilih produk "
                            "atau tambah saldo dari menu terbaru."
                        ),
                    )
                else:
                    self._handle_text(chat_id, data, from_callback=True)

    def _handle_text(
        self, chat_id: int, text: str, from_callback: bool = False
    ) -> None:
        command, args = self._command(text)
        self.touch_state(chat_id)
        self.cleanup_legacy_beli_pin(chat_id)
        lock = self._chat_lock(chat_id)
        # Queue updates per chat instead of dropping the ones that arrive
        # while a slow provider call is still running.
        with lock:
            self._restore_state(chat_id)
            self._handle_text_locked(
                chat_id, text, command, args, from_callback=from_callback
            )

    def _open_order_review(
        self, chat_id: int, product: dict[str, object], customer_no: str
    ) -> None:
        """Validasi nomor tujuan, lalu tampilkan layar review tanpa memotong saldo."""
        try:
            normalized = self.service.validate_customer_no(product, customer_no)
        except ValueError as error:
            self.set_selected_product(chat_id, product)
            self.clear_pending_order(chat_id)
            self.send_message(
                chat_id,
                "<b>Pesanan gagal</b>\n\n"
                f"{html.escape(str(error))}\n\n"
                "Kirim nomor tujuan yang benar, atau buka daftar produk.",
                recovery_keyboard(),
            )
            return
        self.set_selected_product(chat_id, product)
        self.set_pending_order(chat_id, product, normalized)
        self.send_message(
            chat_id,
            review_order_text(product, normalized),
            review_order_keyboard(),
        )

    def _finalize_order(
        self, chat_id: int, product: dict[str, object], customer_no: str
    ) -> dict[str, object]:
        """Buat pesanan nyata dan tampilkan hasilnya dengan tombol keluar."""
        order = self.service.order(
            str(product["buyer_sku_code"]), customer_no, chat_id=chat_id
        )
        order = self._attach_chat_id(chat_id, order)
        self.set_last_invoice(chat_id, str(order["invoice"]))
        self.clear_selected_product(chat_id)
        self.clear_pending_order(chat_id)
        invoice = str(order["invoice"])
        result_sent = False
        try:
            self.send_message(
                chat_id,
                "<b>Pesanan Dibuat</b>\n\n"
                f"Invoice: <code>{invoice}</code>\n"
                f"Produk: <b>{product_display_name(order['product'])}</b>\n"
                f"Status: <b>{order['status']}</b>\n\n"
                "Gunakan tombol <b>Segarkan status</b> untuk memantau.",
                order_result_keyboard(invoice),
            )
            result_sent = True
        except Exception as error:
            print(f"Telegram message failed: {error}", flush=True)
        if not result_sent:
            # Kembalikan produk supaya pengguna bisa membuka ulang pesanan ini
            # saat pesan hasil gagal terkirim. Dedupe order mencegah tagihan ganda.
            self.set_selected_product(chat_id, product)
            self.safe_send_message(
                chat_id,
                "\u26a0\ufe0f Pesanan sudah dibuat, tetapi pesan gagal dikirim. "
                f"Kirim <code>/status {invoice}</code> untuk memantau.",
            )
        return order

    def _confirm_pending_order(self, chat_id: int) -> None:
        """Tombol Bayar: satu pesanan per review, aman dari tap ganda."""
        pending = self._pending_orders.get(chat_id)
        if not pending:
            self.send_message(
                chat_id,
                "<b>Tidak ada pesanan menunggu konfirmasi</b>\n\n"
                "Pilih produk, lalu kirim nomor tujuan untuk membuat review baru.",
                recovery_keyboard(),
            )
            return
        product = pending.get("product")
        customer_no = pending.get("customer_no")
        if not isinstance(product, dict) or not product.get("buyer_sku_code"):
            self.clear_pending_order(chat_id)
            self.send_message(
                chat_id,
                "<b>Pesanan tidak dapat dilanjutkan</b>\n\n"
                "Muat ulang daftar produk dan pilih kembali.",
                recovery_keyboard(),
            )
            return
        # Hapus review lebih dulu supaya tap ganda tidak membuat dua transaksi.
        self.clear_pending_order(chat_id)
        try:
            self.safe_send_message(chat_id, "\u23f3 <b>Memproses pesanan\u2026</b>")
            self._finalize_order(chat_id, product, str(customer_no or ""))
        except sqlite3.Error as error:
            self.set_selected_product(chat_id, product)
            self.send_message(
                chat_id,
                "<b>Pesanan gagal</b>\n\n"
                f"Penyimpanan pesanan bermasalah: {html.escape(str(error))}",
                recovery_keyboard(),
            )
        except (KeyError, ValueError, RuntimeError, urllib.error.URLError) as error:
            self.set_selected_product(chat_id, product)
            self.send_message(
                chat_id,
                "<b>Pesanan gagal</b>\n\n"
                f"{html.escape(str(getattr(error, 'reason', error)))}\n\n"
                "Kirim ulang nomor tujuan untuk mencoba lagi.",
                recovery_keyboard(),
            )

    def _amend_pending_order(self, chat_id: int) -> None:
        """Tombol Ubah nomor: buang review, sisakan produk tetap terpilih."""
        pending = self._pending_orders.get(chat_id)
        product = self._selected_products.get(chat_id)
        if isinstance(pending, dict) and isinstance(pending.get("product"), dict):
            product = pending["product"]
        self.clear_pending_order(chat_id)
        if not product:
            self.send_start_dashboard(
                chat_id, notice="<b>Pilih produk terlebih dahulu.</b>"
            )
            return
        self.set_selected_product(chat_id, product)
        index = 1
        sku = str(product.get("buyer_sku_code", ""))
        for position, candidate in enumerate(self._catalog_numbers.get(chat_id, []), 1):
            if str(candidate.get("buyer_sku_code", "")) == sku:
                index = position
                break
        self.send_message(
            chat_id,
            selected_product_text(product),
            selected_product_keyboard(index),
        )

    def _handle_v1_callback(self, chat_id: int, data: str) -> None:
        """Callback ber-versi: pindah halaman, pilih produk, batalkan pilihan."""
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else ""
        if action in {"cancel", "abort"}:
            self.clear_selected_product(chat_id)
            self.clear_pending_order(chat_id)
            notice = (
                "<b>Pilihan dibatalkan.</b>"
                if action == "cancel"
                else "<b>Pesanan dibatalkan.</b>"
            )
            self.send_start_dashboard(chat_id, notice=notice)
            return
        if action == "help":
            self.send_message(
                chat_id,
                "<b>Bantuan admin</b>\n\n"
                "Sertakan nomor invoice agar admin bisa memeriksa pesanan.\n"
                f"Invoice terakhir: <code>{self._last_invoices.get(chat_id, '-')}</code>\n\n"
                "Admin toko: hubungi pemilik bot di Telegram.",
                {
                    "inline_keyboard": [
                        [{"text": "Cek Status", "callback_data": f"/status {self._last_invoices.get(chat_id, '')}".strip()}],
                        [{"text": "Menu Utama", "callback_data": "/start"}],
                    ]
                },
            )
            return
        if action == "pay":
            self._confirm_pending_order(chat_id)
            return
        if action == "edit":
            self._amend_pending_order(chat_id)
            return
        if len(parts) < 3:
            self.send_message(
                chat_id,
                "Menu tidak dikenali. Muat ulang daftar produk.",
                recovery_keyboard(),
            )
            return
        try:
            number = int(parts[2])
        except (TypeError, ValueError):
            self.send_message(
                chat_id,
                "Menu tidak dikenali. Muat ulang daftar produk.",
                recovery_keyboard(),
            )
            return
        catalog = self._catalog_numbers.get(chat_id, [])
        if not catalog:
            self.send_start_dashboard(
                chat_id,
                notice=(
                    "<b>Daftar produk perlu dimuat ulang</b>\n\n"
                    "Silakan pilih produk dari menu terbaru."
                ),
            )
            return
        if action == "page":
            page = clamp_page(number, len(catalog))
            self.send_message(
                chat_id,
                format_product_list(catalog, page),
                product_page_keyboard(catalog, page),
            )
            return
        if action == "item":
            index = number - 1
            if not 0 <= index < len(catalog):
                self.send_message(
                    chat_id,
                    "Nomor produk tidak ada di daftar. Muat ulang daftar produk.",
                    recovery_keyboard(),
                )
                return
            product = catalog[index]
            self.set_selected_product(chat_id, product)
            self.send_message(
                chat_id,
                selected_product_text(product),
                selected_product_keyboard(number),
            )
            return
        self.send_message(
            chat_id,
            "Menu tidak dikenali. Muat ulang daftar produk.",
            recovery_keyboard(),
        )

    def _handle_text_locked(
        self,
        chat_id: int,
        text: str,
        command: str,
        args: list[str],
        from_callback: bool = False,
    ) -> None:
        try:
            if command in {"sembunyikan", "hideangka"}:
                self.hide_product_keypad(chat_id)
                return
            if command in {"angka", "tampilkanangka"}:
                self.show_product_keypad(chat_id)
                return
            if from_callback and text.strip().startswith("v1:"):
                self._handle_v1_callback(chat_id, text.strip())
                return
            if from_callback and command.isdigit():
                # Dashboard number buttons stay tappable after a product was
                # selected. They must switch the product, never be read as a
                # customer number.
                catalog = self._catalog_numbers.get(chat_id, [])
                index = int(command) - 1
                if 0 <= index < len(catalog):
                    product = catalog[index]
                    self.set_selected_product(chat_id, product)
                    self.send_message(
                        chat_id,
                        f"Produk dipilih: <b>{html.escape(compact_product_name(str(product['product_name'])))}</b>\n"
                        f"Harga: <code>{TelegramStoreService.format_rupiah(int(product.get('sale_price', product.get('price', 0))))}</code>\n\n"
                        "Kirim nomor tujuan sekarang.",
                        {"remove_keyboard": True},
                    )
                    return
                self.send_message(
                    chat_id,
                    "Nomor produk tidak ada di daftar. Buka /start untuk memuat ulang.",
                    recovery_keyboard(),
                )
                return
            if self.is_plain_text(text) and chat_id in self._selected_products:
                self._open_order_review(chat_id, self._selected_products[chat_id], text)
                return
            if command.isdigit() and (chat_id in self._catalog_numbers or chat_id in self._deposit_amounts):
                catalog = self._catalog_numbers.get(chat_id, [])
                index = int(command) - 1
                if 0 <= index < len(catalog):
                    product = catalog[index]
                    self.set_selected_product(chat_id, product)
                    self.send_message(
                        chat_id,
                        f"Produk dipilih: <b>{html.escape(compact_product_name(str(product['product_name'])))}</b>\n"
                        f"Harga: <code>{TelegramStoreService.format_rupiah(int(product.get('sale_price', product.get('price', 0))))}</code>\n\n"
                        "Kirim nomor tujuan sekarang.",
                        {"remove_keyboard": True},
                    )
                    return
                if chat_id in self._deposit_amounts:
                    amount = int(command)
                    if amount < 200_000:
                        self.send_message(chat_id, "Minimal deposit Digiflazz adalah Rp 200.000.")
                        return
                    self._deposit_amounts.pop(chat_id, None)
                    self._drop_state(chat_id, 'deposit_amounts')
                    self.send_message(
                        chat_id,
        format_bank_menu(amount),
                        bank_keyboard(amount, getattr(self, "mode", "prod")),
                    )
                    return
                if command.isdigit() and chat_id in self._catalog_numbers:
                    self.send_message(
                        chat_id,
                        "Nomor produk tidak ada di daftar. Ketik /produk untuk memuat ulang.",
                        recovery_keyboard(),
                    )
                    return
            if command == "perintah":
                self.send_start_dashboard(chat_id)
                return
            if self.is_plain_text(text) and chat_id in self._hermes_chat_sessions:
                self._contact_hermes(chat_id, text.strip())
                return
            if command == "nominal":
                self.set_deposit_amount(chat_id, 0)
                self.clear_deposit_bank(chat_id)
                self.clear_selected_product(chat_id)
                self._catalog_numbers.pop(chat_id, None)
                self._drop_state(chat_id, 'catalog')
                self.send_message(
                    chat_id,
                    "Kirim nominal deposit.\nMinimal <b>Rp 200.000</b>.",
                )
                return
            if command.isdigit() and chat_id in self._deposit_amounts:
                amount = int(command)
                if amount < 200_000:
                    self.send_message(chat_id, "Minimal deposit Digiflazz adalah Rp 200.000.")
                    return
                self._deposit_amounts.pop(chat_id, None)
                self._drop_state(chat_id, 'deposit_amounts')
                self.send_message(
                    chat_id,
                    format_bank_menu(amount),
                    bank_keyboard(amount, getattr(self, "mode", "prod")),
                )
                return
            if self.is_plain_text(text) and self._deposit_amounts.get(chat_id) == 0:
                typed_amount = self._parse_deposit_amount(text)
                if typed_amount <= 0:
                    self.send_message(
                        chat_id, "Nominal deposit tidak valid. Kirim angka minimal Rp 200.000."
                    )
                    return
                if typed_amount < 200_000:
                    self.send_message(chat_id, "Minimal deposit Digiflazz adalah Rp 200.000.")
                    return
                self._deposit_amounts.pop(chat_id, None)
                self._drop_state(chat_id, 'deposit_amounts')
                self.send_message(
                    chat_id,
                    format_bank_menu(typed_amount),
                    bank_keyboard(typed_amount, getattr(self, "mode", "prod")),
                )
                return
            if chat_id in self._deposit_banks and not text.strip():
                self.send_message(chat_id, "Nama pemilik rekening wajib diisi.")
                return
            if self.is_plain_text(text) and chat_id in self._deposit_banks:
                amount, bank = self._deposit_banks[chat_id]
                owner_name = self.deposit_owner_name or text.strip()
                if owner_name:
                    self._deposit_banks.pop(chat_id, None)
                    self._drop_state(chat_id, 'deposit_banks')
                    self._deposit_amounts.pop(chat_id, None)
                    self._drop_state(chat_id, 'deposit_amounts')
                    self._send_deposit_ticket(chat_id, amount, bank, owner_name)
                else:
                    self.send_message(chat_id, "Nama pemilik rekening wajib diisi.")
                return
            if command in {"start", "help", "bantuan"}:
                self.send_start_dashboard(chat_id)
            elif command in {"produk", "product"}:
                self.safe_send_message(chat_id, "⏳ <b>Memuat produk…</b>")
                try:
                    products = self.service.list_products(
                        " ".join(args), limit=CATALOG_FETCH_LIMIT
                    )
                except Exception as error:
                    self.send_message(
                        chat_id,
                        "❌ <b>Daftar produk gagal dimuat</b>\n\n"
                        f"{html.escape(str(getattr(error, 'reason', error)))}\n\n"
                        "Coba lagi, atau buka menu utama.",
                        recovery_keyboard(),
                    )
                    return
                ordered = sorted(products, key=product_priority)
                self.clear_selected_product(chat_id)
                self.set_catalog(chat_id, ordered)
                if not products:
                    self.send_message(
                        chat_id,
                        "Produk tidak ditemukan. Coba kata kunci lain.",
                        recovery_keyboard(),
                    )
                    return
                self.send_message(
                    chat_id,
                    format_product_list(ordered, 1),
                    product_page_keyboard(ordered, 1),
                )
            elif command == "pilih":
                if not args:
                    self.send_message(chat_id, "Format: /pilih <SKU>")
                    return
                try:
                    product = self.service.find_product(args[0])
                except ValueError as error:
                    self.send_message(chat_id, str(error))
                    return
                except Exception as error:
                    self.send_message(chat_id, f"Daftar produk gagal dimuat: {error}")
                    return
                self.set_selected_product(chat_id, product)
                harga = int(product.get("sale_price", product.get("price", 0)))
                self.send_message(
                    chat_id,
                    f"Produk dipilih: <b>{html.escape(compact_product_name(str(product['product_name'])))}</b>\n"
                    f"Harga: <code>{TelegramStoreService.format_rupiah(harga)}</code>\n\n"
                    "Kirim nomor tujuan sekarang.",
                    {"remove_keyboard": True},
                )
            elif command == "beli":
                if not args:
                    self.send_message(
                        chat_id,
                        "<b>Menu Beli sudah dihapus</b>\n\n"
                        "Buka <b>Daftar Produk</b>, pilih nomor produk, "
                        "lalu kirim nomor tujuan.",
                        {
                            "inline_keyboard": [
                                [
                                    {"text": "Daftar Produk", "callback_data": "/produk"},
                                    {"text": TOPUP_MENU_LABEL, "callback_data": "/tambahsaldo"},
                                ]
                            ]
                        },
                    )
                    return
                if len(args) != 2:
                    self.send_message(chat_id, "Format: /beli <SKU> <nomor/id tujuan>")
                    return
                self.safe_send_message(chat_id, "⏳ <b>Memproses pesanan…</b>")
                order = self.service.order(args[0], " ".join(args[1:]), chat_id=chat_id)
                order = self._attach_chat_id(chat_id, order)
                self.set_last_invoice(chat_id, str(order["invoice"]))
                self.send_message(
                    chat_id,
                    "<b>Pesanan Dibuat</b>\n\n"
                    f"Invoice: <code>{order['invoice']}</code>\n"
                        f"Produk: <b>{product_display_name(order['product'])}</b>\n"
                    f"Status: <b>{order['status']}</b>\n\n"
                    "Gunakan <code>/status " + str(order['invoice']) + "</code> untuk memantau.",
                )
            elif command in {"status", "cekstatus"}:
                try:
                    balance = self.service.digiflazz.balance()
                except Exception as error:
                    print(f"Cek saldo gagal: {error}", flush=True)
                    balance = None
                invoice = args[0] if args else self._last_invoices.get(chat_id)
                if not invoice:
                    self.send_message(
                        chat_id,
                        f"Saldo: {format_balance(balance)}\n\n"
                        "Belum ada transaksi di chat ini.\n"
                        "Kirim <code>/status &lt;invoice&gt;</code> untuk memeriksa invoice tertentu.",
                    )
                    return
                try:
                    stored = self.service.orders.find(invoice)
                except KeyError:
                    self.send_message(
                        chat_id,
                        "<b>Invoice tidak ditemukan</b>\n\n"
                        f"Invoice: <code>{invoice}</code>",
                    )
                    return
                order_chat = stored.get("chat_id")
                if order_chat is not None and int(order_chat) != chat_id:
                    self.send_message(
                        chat_id,
                        "<b>Invoice tidak ditemukan</b>\n\n"
                        f"Invoice: <code>{invoice}</code>",
                    )
                    return
                self.safe_send_message(chat_id, "⏳ <b>Memeriksa status…</b>")
                order = self.service.status(invoice)
                self.safe_send_message(
                    chat_id,
                    status_screen_text(order, balance, order.get("provider_error")),
                    order_status_keyboard(str(order["invoice"]), order["status"]),
                )
            elif command in {"saldo", "tambahsaldo"}:
                self._deposit_flow_ids[chat_id] = (
                    self._deposit_flow_ids.get(chat_id, 0) + 1
                )
                self._deposit_ticket_cache.pop(chat_id, None)
                try:
                    balance = self.service.digiflazz.balance()
                except Exception as error:
                    print(f"Cek saldo gagal: {error}", flush=True)
                    balance = None
                mode = getattr(self, "mode", "prod")
                nominal_keyboard = {
                    "inline_keyboard": [
                        [
                            {"text": f"Rp {nominal:,.0f}".replace(",", "."), "callback_data": f"/isidaldo {nominal}"},
                        ]
                        for nominal in DEPOSIT_NOMINALS
                    ] + [[{"text": "Input Nominal", "callback_data": "/nominal"}]]
                }
                self.send_message(chat_id, format_deposit_menu(balance, mode), nominal_keyboard)
            elif command == "ceksaldo":
                if not args:
                    self.send_message(chat_id, "Format: /ceksaldo <tiket deposit>")
                    return
                ticket_no = args[0]
                find_deposit = getattr(self.service.orders, "find_deposit", None)
                if find_deposit is None:
                    self.send_message(chat_id, "Tiket deposit tidak ditemukan.")
                    return
                try:
                    ticket = find_deposit(ticket_no)
                except KeyError:
                    self.send_message(chat_id, "Tiket deposit tidak ditemukan.")
                    return
                ticket_chat = ticket.get("chat_id")
                if ticket_chat is not None and int(ticket_chat) != chat_id:
                    self.send_message(chat_id, "Tiket deposit ini bukan milik chat ini.")
                    return
                if ticket.get("status") == "Sukses":
                    self.send_message(
                        chat_id,
                        "<b>Deposit Sudah Dikonfirmasi</b>\n\n"
                        f"Nominal: <code>{TelegramStoreService.format_rupiah(int(ticket.get('amount', 0)))}</code>\n"
                        f"Saldo sekarang: {format_balance(ticket.get('balance_after'))}",
                    )
                    return
                created_at = float(ticket.get("created_at") or 0)
                if created_at and time.time() - created_at > self.DEPOSIT_TTL_SECONDS:
                    self.send_message(
                        chat_id,
                        "<b>Tiket deposit kedaluwarsa</b>\n\n"
                        "Virtual Account ini sudah lewat masa berlaku. Buat tiket baru "
                        "melalui menu Tambah Saldo.",
                    )
                    return
                if "balance_before" not in ticket:
                    self.send_message(
                        chat_id,
                        "<b>Saldo awal tiket tidak tersedia</b>\n\n"
                        "Tiket ini dibuat saat cek saldo gagal, jadi deposit tidak bisa dikonfirmasi otomatis.",
                    )
                    return
                try:
                    balance = int(self.service.digiflazz.balance())
                except Exception as error:
                    self.send_message(chat_id, f"Cek saldo gagal: {getattr(error, 'reason', error)}")
                    return
                if not ticket.get("amount"):
                    self.send_message(
                        chat_id,
                        "<b>Nominal tiket tidak tersedia</b>\n\n"
                        "Tiket ini tidak menyimpan nominal deposit, jadi tidak bisa dikonfirmasi otomatis.",
                    )
                    return
                amount = int(ticket["amount"])
                balance_before = int(ticket["balance_before"])
                other_mutations = self.service.balance_effect_total(chat_id) - int(
                    ticket.get("balance_effect", 0) or 0
                )
                expected = balance_before + amount + other_mutations
                if balance >= expected:
                    ticket["status"] = "Sukses"
                    ticket["balance_after"] = balance
                    self.service.orders.save_deposit(ticket)
                    self._rebase_pending_deposits(chat_id, amount, ticket_no)
                    self.send_message(
                        chat_id,
                        "<b>Saldo Berhasil Ditambahkan</b>\n\n"
                        f"Nominal: <code>{TelegramStoreService.format_rupiah(amount)}</code>\n"
                        f"Saldo sekarang: <code>{TelegramStoreService.format_rupiah(balance)}</code>",
                        deposit_success_keyboard(),
                    )
                    return
                self.send_message(
                    chat_id,
                    "<b>Saldo Belum Masuk</b>\n\n"
                    f"Nominal: <code>{TelegramStoreService.format_rupiah(amount)}</code>\n"
                    f"Saldo saat ini: <code>{TelegramStoreService.format_rupiah(balance)}</code>\n"
                    f"Saldo minimal yang diharapkan: <code>{TelegramStoreService.format_rupiah(expected)}</code>\n\n"
                    "Tunggu beberapa saat lalu tekan Cek Saldo Masuk lagi.",
                    deposit_ticket_keyboard(ticket_no),
                )
            elif command == "mode":
                mode = getattr(self, "mode", "prod")
                mode_label = "Production" if mode == "prod" else "Sandbox"
                self.send_message(
                    chat_id,
                    f"<b>Mode Transaksi</b>\n\nMode saat ini: <b>{mode_label}</b>\n\n"
                    "Gunakan <code>/prod</code> untuk production dan <code>/sandbox</code> untuk pengujian.",
                )
            elif command == "health":
                try:
                    balance = self.service.digiflazz.balance()
                    digiflazz_status = "OK"
                except Exception:
                    digiflazz_status = "Gagal"
                    balance = 0
                try:
                    product_count = len(self.service.catalog.get_all()) if self.service.catalog else 0
                except Exception:
                    product_count = 0
                mode_label = "Production" if getattr(self, "mode", "prod") == "prod" else "Sandbox"
                code_line = "Kode: <b>Belum di-restart</b>" if code_stale() else "Kode: <b>Terbaru</b>"
                try:
                    offset = int(self.update_offset_store.get_update_offset()) if self.update_offset_store else None
                    state_status = "OK" if self.update_offset_store else "Belum aktif"
                except Exception:
                    state_status = "Gagal"
                    offset = None
                try:
                    db_integrity = (
                        str(self.update_offset_store.connection.execute("PRAGMA integrity_check").fetchone()[0]).upper()
                        if self.update_offset_store else None
                    )
                except Exception:
                    db_integrity = None
                integrity_status = "OK" if db_integrity == "OK" else (db_integrity or "Belum aktif")
                cache_line = f"Cache produk: <b>{product_count} produk</b>"
                state_lines = f"State DB: <b>{state_status}</b>"
                state_lines += f"\nIntegritas DB: <b>{integrity_status}</b>"
                if offset is not None:
                    state_lines += f"\nUpdate offset: <code>{offset}</code>"
                self.send_message(
                    chat_id,
                    "<b>Status Bot</b>\n\n"
                    "Polling: <b>OK</b>\n"
                    f"Digiflazz: <b>{digiflazz_status}</b>\n"
                    f"Saldo: <code>{TelegramStoreService.format_rupiah(balance)}</code>\n"
                    f"Mode: <b>{mode_label}</b>\n"
                    f"{code_line}\n"
                    f"{cache_line}\n"
                    f"{state_lines}",
                )
            elif command == "prod":
                if self.locked_mode:
                    self.send_message(
                        chat_id,
                        "<b>Mode dikunci</b>\n\n"
                        "Bot ini dipasang dalam mode sandbox. "
                        "Perintah <code>/prod</code> tidak tersedia.",
                    )
                    return
                self.mode = "prod"
                self._selected_products.clear()
                self._deposit_amounts.clear()
                self._deposit_banks.clear()
                self.service.digiflazz.set_mode("prod")
                self.service.testing = False
                self.send_message(chat_id, "<b>Mode Production aktif.</b>\nSemua transaksi akan diproses nyata.")
            elif command == "sandbox":
                try:
                    self.service.digiflazz.set_mode("sandbox")
                except RuntimeError as error:
                    self.send_message(chat_id, f"<b>Mode Sandbox gagal diaktifkan.</b>\n{error}")
                    return
                self.mode = "sandbox"
                self._selected_products.clear()
                self._deposit_amounts.clear()
                self._deposit_banks.clear()
                self.service.testing = True
                self.send_message(chat_id, "<b>Mode Sandbox aktif.</b>\nTransaksi ditandai testing=True.")
            elif command == "bank":
                amount = self._parse_deposit_amount(args[0]) if args else 0
                if amount < 200_000:
                    self.send_message(chat_id, "Minimal deposit Digiflazz adalah Rp 200.000.")
                    return
                if len(args) < 2:
                    self.send_message(chat_id, "Format: /bank <nominal> <bank>")
                    return
                bank = normalize_bank(args[1], getattr(self, "mode", "prod"))
                if bank is None:
                    self.send_message(
                        chat_id,
                        "<b>Bank tidak didukung</b>\n\n"
                        "Gunakan salah satu bank pada menu Tambah Saldo.",
                    )
                    return
                if self.deposit_owner_name:
                    self._deposit_amounts.pop(chat_id, None)
                    self._drop_state(chat_id, 'deposit_amounts')
                    self._send_deposit_ticket(
                        chat_id, amount, bank, self.deposit_owner_name
                    )
                else:
                    self.set_deposit_bank(chat_id, amount, bank)
                    self.send_message(
                        chat_id,
                        f"<b>Deposit {TelegramStoreService.format_rupiah(amount)}</b>\n"
                        f"Langkah {DEPOSIT_STEP_TOTAL} dari {DEPOSIT_STEP_TOTAL}\n\n"
                        f"Bank: <b>{bank}</b>\n"
                        "Kirim nama pemilik rekening.",
                    )
                return
            elif command == "isidaldo":
                amount = self._parse_deposit_amount(args[0]) if args else 0
                if amount < 200_000:
                    self.send_message(chat_id, "Minimal deposit Digiflazz adalah Rp 200.000.")
                    return
                if len(args) == 1:
                    self._deposit_amounts[chat_id] = amount
                    self.clear_deposit_bank(chat_id)
                    self.send_message(
                        chat_id,
                        format_bank_menu(amount),
                        bank_keyboard(amount, getattr(self, "mode", "prod")),
                    )
                    return
                if len(args) == 2:
                    bank = normalize_bank(args[1], getattr(self, "mode", "prod"))
                    if bank is None:
                        self.send_message(
                            chat_id,
                            "<b>Bank tidak didukung</b>\n\n"
                            "Gunakan salah satu bank pada menu Tambah Saldo.",
                        )
                        return
                    if self.deposit_owner_name:
                        self._deposit_amounts.pop(chat_id, None)
                        self._drop_state(chat_id, 'deposit_amounts')
                        self._send_deposit_ticket(
                            chat_id, amount, bank, self.deposit_owner_name
                        )
                        return
                    self.set_deposit_bank(chat_id, amount, bank)
                    self.send_message(
                        chat_id,
                        f"<b>Deposit {TelegramStoreService.format_rupiah(amount)}</b>\n"
                        f"Langkah {DEPOSIT_STEP_TOTAL} dari {DEPOSIT_STEP_TOTAL}\n\n"
                        f"Bank: <b>{bank}</b>\n"
                        "Kirim nama pemilik rekening.",
                    )
                    return
                self._deposit_amounts.pop(chat_id, None)
                self._drop_state(chat_id, 'deposit_amounts')
                bank = normalize_bank(args[1], getattr(self, "mode", "prod"))
                if bank is None:
                    self.send_message(
                        chat_id,
                        "<b>Bank tidak didukung</b>\n\n"
                        "Gunakan salah satu bank pada menu Tambah Saldo.",
                    )
                    return
                self._send_deposit_ticket(
                    chat_id, amount, bank, " ".join(args[2:])
                )
            elif command in {"hermes", "starthermes", "statushermes"}:
                if self.hermes_status is None:
                    self.send_message(chat_id, "Status Hermes belum tersedia.")
                else:
                    self.send_message(chat_id, self.hermes_status.summary())
            elif command in {"hermeslive", "livehermes"}:
                self._start_hermes_live(chat_id)
            elif command in {"hermesstop", "stophermes"}:
                self._stop_hermes_live(chat_id)
            elif command in {"hubungihermes", "tanyahermes"}:
                if self.hermes_chat is None:
                    self.send_message(chat_id, "Hermes belum tersedia.")
                    return
                self._hermes_chat_sessions.add(chat_id)
                if not args:
                    self.send_message(chat_id, "Mode komunikasi Hermes aktif. Kirim pesan biasa; gunakan /akhirihermes untuk berhenti.")
                else:
                    self._contact_hermes(chat_id, " ".join(args))
            elif command in {"akhirihermes", "tutuphermes"}:
                if chat_id not in self._hermes_chat_sessions:
                    self.send_message(chat_id, "Mode komunikasi Hermes tidak aktif.")
                else:
                    self._hermes_chat_sessions.discard(chat_id)
                    self.send_message(chat_id, "Mode komunikasi Hermes diakhiri.")
            else:
                self.send_message(chat_id, "Perintah tidak dikenal. Gunakan /help.")
        except (KeyError, ValueError) as error:
            self.send_message(chat_id, f"Gagal: {error}")
        except RuntimeError as error:
            self.send_message(chat_id, f"Digiflazz gagal diproses: {error}")
        except urllib.error.URLError as error:
            self.send_message(chat_id, f"Digiflazz gagal diproses: {error.reason}")

    def _attach_chat_id(self, chat_id: int, order: dict[str, object]) -> dict[str, object]:
        """Remember which chat owns an invoice so other chats cannot read its status."""
        if order.get("chat_id") is not None:
            return order
        try:
            stored = self.service.orders.find(str(order["invoice"]))
        except Exception:
            stored = {}
        if stored.get("chat_id") is not None:
            return {**order, "chat_id": stored["chat_id"]}
        updated = {**order, "chat_id": int(chat_id)}
        try:
            self.service.orders.save(updated)
        except Exception as error:
            print(f"Gagal menyimpan pemilik invoice: {error}", flush=True)
        return updated

    def _rebase_pending_deposits(self, chat_id: int, amount: int, confirmed_ticket: str) -> None:
        """Move already confirmed credit into the baseline of other pending tickets."""
        find_pending = getattr(self.service.orders, "find_pending_deposits", None)
        save_deposit = getattr(self.service.orders, "save_deposit", None)
        if find_pending is None or save_deposit is None:
            return
        try:
            pending = find_pending()
        except Exception as error:
            print(f"Rekonsiliasi tiket deposit gagal: {error}", flush=True)
            return
        for other in pending:
            if str(other.get("notes", "")) == confirmed_ticket:
                continue
            if other.get("chat_id") != chat_id:
                continue
            if "balance_before" not in other:
                continue
            other["balance_before"] = int(other["balance_before"]) + int(amount)
            try:
                save_deposit(other)
            except Exception as error:
                print(f"Rekonsiliasi tiket deposit gagal: {error}", flush=True)

    def touch_state(self, chat_id: int, now: float | None = None) -> float:
        timestamp = time.monotonic() if now is None else now
        self._state_last_seen[chat_id] = timestamp
        return timestamp

    def cleanup_expired_state(self, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        expired = [
            chat_id
            for chat_id, seen_at in self._state_last_seen.items()
            if current - seen_at >= self.STATE_TTL_SECONDS
        ]
        for chat_id in expired:
            self._catalog_numbers.pop(chat_id, None)
            self._selected_products.pop(chat_id, None)
            self._deposit_amounts.pop(chat_id, None)
            self._deposit_banks.pop(chat_id, None)
            self._state_last_seen.pop(chat_id, None)
            for field in ("catalog", "selected", "deposit_amounts", "deposit_banks"):
                self._drop_state(chat_id, field)

    def _start_hermes_live(self, chat_id: int) -> None:
        if self.hermes_status is None:
            self.send_message(chat_id, "Status Hermes belum tersedia.")
            return
        if chat_id in self._hermes_live:
            self.send_message(chat_id, "Monitoring Hermes live sudah aktif.")
            return

        stop_event = threading.Event()
        self._hermes_live[chat_id] = stop_event
        thread = threading.Thread(
            target=self._run_hermes_live,
            args=(chat_id, stop_event),
            daemon=True,
        )
        self.send_message(chat_id, "Monitoring Hermes live aktif selama 1 menit. Update dikirim saat ada perubahan.")
        thread.start()

    def _stop_hermes_live(self, chat_id: int) -> None:
        stop_event = self._hermes_live.pop(chat_id, None)
        if stop_event is None:
            self.send_message(chat_id, "Monitoring Hermes live tidak aktif.")
            return
        stop_event.set()
        self.send_message(chat_id, "Monitoring Hermes live dihentikan.")

    def _run_hermes_live(self, chat_id: int, stop_event: threading.Event) -> None:
        last_summary: str | None = None
        updates = 0
        started_at = time.monotonic()
        expired = False
        try:
            while not stop_event.is_set():
                remaining = self.live_duration_seconds - (time.monotonic() - started_at)
                if remaining <= 0:
                    expired = True
                    break
                try:
                    summary = self.hermes_status.summary() if self.hermes_status else "Status Hermes belum tersedia."
                except Exception as error:
                    summary = f"Status Hermes gagal dimuat: {error}"
                if summary != last_summary:
                    self.send_message(chat_id, summary)
                    last_summary = summary
                updates += 1
                if self.live_max_updates is not None and updates >= self.live_max_updates:
                    expired = True
                    break
                if stop_event.wait(min(self.live_interval, remaining)):
                    break
            if expired and not stop_event.is_set():
                self.send_message(chat_id, "Sesi monitoring Hermes 1 menit selesai.")
        finally:
            if self._hermes_live.get(chat_id) is stop_event:
                self._hermes_live.pop(chat_id, None)

    def _contact_hermes(self, chat_id: int, question: str) -> None:
        if self.hermes_chat is None:
            self.send_message(chat_id, "Hermes belum tersedia.")
            return
        if chat_id in self._hermes_chat_busy:
            self._hermes_chat_pending[chat_id] = question
            self.send_message(
                chat_id,
                "Hermes sedang menjawab pertanyaan sebelumnya. Pesan ini akan dikirim setelah selesai.",
            )
            return

        self._hermes_chat_busy.add(chat_id)
        self.send_message(chat_id, "Menghubungi Hermes...")
        thread = threading.Thread(
            target=self._run_hermes_chat,
            args=(chat_id, question),
            daemon=True,
        )
        thread.start()

    def _run_hermes_chat(self, chat_id: int, question: str) -> None:
        try:
            answer = self.hermes_chat.ask(question) if self.hermes_chat else "Hermes belum tersedia."
            self.send_message(chat_id, answer)
        except Exception as error:
            self.send_message(chat_id, f"Gagal menghubungi Hermes: {error}")
        finally:
            self._hermes_chat_busy.discard(chat_id)
            pending_question = self._hermes_chat_pending.pop(chat_id, None)
        if pending_question:
            self._contact_hermes(chat_id, pending_question)

    def get_updates(self, offset: int = 0) -> list[dict[str, object]]:
        url = f"{self.api_base_url}/bot{self.token}/getUpdates?offset={offset}&timeout=25"
        try:
            with urllib.request.urlopen(url, timeout=35) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise self.telegram_api_error(error) from error
        if not isinstance(payload, dict):
            raise ApiError("Telegram mengembalikan respons yang tidak valid.", payload=payload)
        if payload.get("ok") is False:
            raise ApiError.from_payload(payload)
        result = payload.get("result", [])
        return result if isinstance(result, list) else []

    @staticmethod
    def telegram_api_error(error: urllib.error.HTTPError) -> ApiError:
        try:
            payload: object = json.loads(error.read().decode("utf-8"))
        except Exception:
            payload = None
        if isinstance(payload, dict):
            return ApiError.from_payload(payload, error.code)
        return ApiError(f"Telegram HTTP {error.code}: {error.reason}", error_code=error.code)

    def _throttle_sleep(self, seconds: float) -> None:
        sleep = getattr(self, "sleep", time.sleep)
        sleep(max(float(seconds), 0.0))

    def _backoff_seconds(self, failures: int) -> float:
        """Exponential backoff with a hard cap, safe for arbitrarily many failures."""
        exponent = max(int(failures) - 1, 0)
        if exponent >= 16:
            return self.MAX_POLL_BACKOFF_SECONDS
        return min(2.0 ** exponent, self.MAX_POLL_BACKOFF_SECONDS)

    def _handle_telegram_api_error(self, error: ApiError, failures: int) -> float:
        retry_after = error.retry_after
        if retry_after is None:
            retry_after = self._backoff_seconds(failures)
        retry_after = min(max(float(retry_after), 1.0), self.MAX_RETRY_AFTER_SECONDS)
        print(f"Telegram polling failed: {error}", flush=True)
        self._throttle_sleep(retry_after)
        return retry_after

    COMMAND_SCOPES = (
        {"type": "default"},
        {"type": "all_private_chats"},
        {"type": "all_group_chats"},
    )

    def set_my_commands(self) -> None:
        first_error: Exception | None = None
        for scope in self.COMMAND_SCOPES:
            payload = json.dumps(
                {"commands": bot_commands(self.locked_mode), "scope": scope}
            ).encode("utf-8")
            request = urllib.request.Request(
                f"{self.api_base_url}/bot{self.token}/setMyCommands",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=30):
                    pass
            except Exception as error:
                if first_error is None:
                    first_error = error
                print(
                    f"Telegram setMyCommands scope={scope['type']} failed: {error}",
                    flush=True,
                )
        if first_error is not None:
            raise first_error

    def _auto_reload_enabled(self) -> bool:
        """Reload only when the supervisor is there to respawn us."""
        if os.environ.get("TELEGRAM_STORE_SUPERVISED", "") != "1":
            return False
        return (
            os.environ.get("TELEGRAM_STORE_AUTO_RELOAD", "true").lower() == "true"
        )

    def _restart_if_code_changed(self) -> None:
        if reload_requested():
            # The mode switch CLI drops this marker after rewriting .env.
            if self._auto_reload_enabled():
                logging.warning("reload requested; exiting for supervisor restart")
                raise SystemExit(75)
            logging.warning("reload requested but supervisor is not running; ignored")
            return
        if not self._auto_reload_enabled() or not code_stale():
            return
        logging.warning("bot code changed on disk; exiting for supervisor restart")
        raise SystemExit(75)

    def run(self) -> None:
        logging.info("bot mode=%s", getattr(self, "mode", "prod"))
        try:
            self.set_bot_profile()
        except Exception as error:
            print(f"Telegram profile setup failed: {error}", flush=True)
        try:
            self.set_my_commands()
        except Exception as error:
            print(f"Telegram command setup failed: {error}", flush=True)
        offset = int(self.update_offset_store.get_update_offset()) if self.update_offset_store else 0
        failures = 0
        while True:
            self._restart_if_code_changed()
            try:
                updates = self.get_updates(offset)
            except KeyboardInterrupt:
                break
            except SystemExit as error:
                failures += 1
                delay = self._backoff_seconds(failures)
                print(f"Telegram polling fatal failure, restarting loop: {error}", flush=True)
                self._throttle_sleep(delay)
                continue
            except ApiError as error:
                failures += 1
                self._handle_telegram_api_error(error, failures)
                continue
            except Exception as error:
                failures += 1
                delay = self._backoff_seconds(failures)
                print(f"Telegram polling failed: {error}", flush=True)
                self._throttle_sleep(delay)
                continue
            failures = 0
            if updates is None:
                updates = []
            if not isinstance(updates, list):
                failures = 1
                print(f"Telegram polling returned invalid payload: {type(updates).__name__}", flush=True)
                self._throttle_sleep(1.0)
                continue
            self.cleanup_expired_state()
            for update in updates:
                if not isinstance(update, dict):
                    print("Telegram polling skipped invalid update payload", flush=True)
                    continue
                try:
                    update_id = int(update.get("update_id", 0))
                except (TypeError, ValueError):
                    print("Telegram polling skipped invalid update id", flush=True)
                    continue
                offset = max(offset, update_id + 1)
                if self.update_offset_store:
                    try:
                        self.update_offset_store.set_update_offset(offset)
                    except Exception as error:
                        print(f"Telegram offset state failed: {error}", flush=True)
                try:
                    self.handle_update(update)
                except urllib.error.HTTPError as error:
                    print(f"Telegram update failed: HTTP {error.code}", flush=True)
                    if self.update_offset_store and hasattr(self.update_offset_store, "record_update_error"):
                        try:
                            self.update_offset_store.record_update_error(update_id, f"HTTP {error.code}", update)
                        except Exception as record_error:
                            print(f"Telegram update error persistence failed: {record_error}", flush=True)
                except Exception as error:
                    print(f"Telegram update failed: {error}", flush=True)
                    if self.update_offset_store and hasattr(self.update_offset_store, "record_update_error"):
                        try:
                            self.update_offset_store.record_update_error(update_id, str(error), update)
                        except Exception as record_error:
                            print(f"Telegram update error persistence failed: {record_error}", flush=True)
