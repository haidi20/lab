"""Diagnosa koneksi Digiflazz: IP egress, signature, dan deposit.

Jalankan::

    python -m modules.telegram_store.diagnose            # read-only
    python -m modules.telegram_store.diagnose --deposit  # ikut membuat tiket uji

Modul ini tidak pernah mencetak API key. Tujuannya memisahkan dua kelas
blocker yang sering tertukar:

- ``rc=45`` "IP Anda tidak kami kenali" -> signature benar, IP publik belum
  di-whitelist di dashboard Digiflazz.
- ``rc=41`` "Signature Anda salah" -> kredensial/key salah untuk endpoint.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from typing import Callable

from .bot import load_env_file
from .client import ApiError, DigiflazzClient

IP_MARKER = "IP Anda tidak kami kenali"
SIGNATURE_MARKER = "Signature Anda salah"
RATE_LIMIT_MARKER = "limitasi pengecekan pricelist"
DEPOSIT_PROBE_AMOUNT = 200_000
DEPOSIT_PROBE_BANK = "Flip"

def default_egress_ip(timeout: float = 10) -> str:
    with urllib.request.urlopen("https://api.ipify.org", timeout=timeout) as response:
        return response.read().decode("utf-8").strip()

def _message(error: Exception) -> str:
    return str(getattr(error, "reason", error))

def _classify(message: str) -> str:
    if IP_MARKER in message:
        return "blocked"
    if SIGNATURE_MARKER in message:
        return "blocked"
    if RATE_LIMIT_MARKER in message.lower():
        return "blocked"
    return "failed"

def _probe(name: str, action: Callable[[], str]) -> dict[str, object]:
    try:
        return {"name": name, "status": "ok", "detail": action()}
    except Exception as error:  # noqa: BLE001 - diagnosa harus tetap jalan
        message = _message(error)
        return {"name": name, "status": _classify(message), "detail": message}

def _ip_from_message(message: str) -> str:
    if IP_MARKER not in message:
        return ""
    remainder = message.split(IP_MARKER, 1)[1]
    remainder = remainder.lstrip(": ").strip()
    return remainder.split()[0] if remainder else ""

def _actions_for(probes: list[dict[str, object]], egress_ip: str | None) -> list[str]:
    actions: list[str] = []
    seen: set[str] = set()

    def add(action: str) -> None:
        if action and action not in seen:
            seen.add(action)
            actions.append(action)

    for probe in probes:
        if probe["status"] == "ok":
            continue
        detail = str(probe["detail"])
        if IP_MARKER in detail:
            ip = _ip_from_message(detail) or egress_ip or "(lihat pesan provider)"
            add(
                f"Tambahkan IP {ip} ke whitelist IP akun Digiflazz "
                "(Buyer Area -> Pengaturan Koneksi API), lalu jalankan ulang "
                "diagnosa. Alternatif: set DIGIFLAZZ_PROXY_URL ke proxy dengan "
                "IP yang sudah di-whitelist."
            )
        elif SIGNATURE_MARKER in detail:
            add(
                "Periksa kredensial Digiflazz: DIGIFLAZZ_USERNAME, "
                "DIGIFLAZZ_API_KEY, dan DIGIFLAZZ_DEVELOPMENT_KEY. Endpoint "
                "price-list memakai production key, sedangkan cek-saldo/deposit/"
                "transaksi sandbox memakai development key."
            )
        elif RATE_LIMIT_MARKER in detail.lower():
            add(
                f"{probe['name']} dibatasi provider: {detail}. Tunggu beberapa "
                "saat (biasanya 1-5 menit), lalu jalankan ulang diagnosa. Tidak "
                "perlu mengubah konfigurasi koneksi atau kredensial."
            )
        elif probe["name"] == "egress-ip":
            add(f"Tidak bisa membaca IP publik egress: {detail}")
        else:
            add(
                f"{probe['name']} gagal: {detail}. Periksa koneksi internet "
                "dan DIGIFLAZZ_PROXY_URL (proxy harus hidup dan meneruskan "
                "HTTPS), lalu jalankan ulang diagnosa."
            )
    return actions

def diagnose(
    provider: object,
    *,
    egress_ip: Callable[[], str] | None = None,
    include_deposit: bool = False,
) -> dict[str, object]:
    """Probe provider dan kembalikan laporan yang bisa di-JSON-kan."""
    probes: list[dict[str, object]] = []
    ip_value: str | None = None

    def read_ip() -> str:
        nonlocal ip_value
        ip_value = (egress_ip or default_egress_ip)()
        return ip_value

    probes.append(_probe("egress-ip", read_ip))

    def check_balance() -> str:
        balance = provider.balance()  # type: ignore[attr-defined]
        return f"saldo={int(balance)}"

    probes.append(_probe("cek-saldo", check_balance))

    def check_price_list() -> str:
        products = provider.price_list()  # type: ignore[attr-defined]
        return f"produk={len(products)}"

    probes.append(_probe("price-list", check_price_list))

    if include_deposit:
        def check_deposit() -> str:
            ticket = provider.create_deposit(  # type: ignore[attr-defined]
                DEPOSIT_PROBE_AMOUNT, DEPOSIT_PROBE_BANK, "Diagnose Sandbox"
            )
            if str(ticket.get("rc", "00")) != "00":
                message = str(ticket.get("message") or "Deposit ditolak provider.")
                hint = ticket.get("ip_whitelist_hint")
                raise ApiError(f"{message}\n\n{hint}" if hint else message)
            return f"tiket={ticket.get('notes', '')}"

        probes.append(_probe("deposit", check_deposit))

    return {
        "egress_ip": ip_value,
        "probes": probes,
        "next_actions": _actions_for(probes, ip_value),
    }

def provider_from_env(env_path: str = ".env") -> DigiflazzClient:
    load_env_file(env_path, override=True)
    username = os.environ.get("DIGIFLAZZ_USERNAME", "").strip()
    api_key = os.environ.get("DIGIFLAZZ_API_KEY", "").strip()
    development_key = os.environ.get("DIGIFLAZZ_DEVELOPMENT_KEY", "").strip()
    sandbox_username = os.environ.get("DIGIFLAZZ_SANDBOX_USERNAME", "").strip()
    allow_production = (
        os.environ.get("DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME", "false").lower()
        == "true"
    )
    client = DigiflazzClient(
        username,
        api_key,
        development_key=development_key or None,
        sandbox_username=sandbox_username or None,
        allow_production_username_for_sandbox=allow_production,
        proxy_url=os.environ.get("DIGIFLAZZ_PROXY_URL", "").strip() or None,
    )
    if os.environ.get("DIGIFLAZZ_TESTING", "false").lower() == "true":
        client.set_mode("sandbox", allow_production_username=allow_production)
    return client

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnosa koneksi Digiflazz")
    parser.add_argument("--env", default=".env")
    parser.add_argument(
        "--deposit",
        action="store_true",
        help="Buat tiket deposit uji (memakai kuota provider, tidak memotong saldo).",
    )
    args = parser.parse_args(argv)

    provider = provider_from_env(args.env)
    report = diagnose(provider, include_deposit=args.deposit)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all(probe["status"] == "ok" for probe in report["probes"]) else 1

if __name__ == "__main__":
    raise SystemExit(main())
