from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from ..bot import TelegramStoreBot
from ..client import ApiError, DigiflazzClient
from ..service import TelegramStoreService
from ..store import SQLiteOrderStore


KNOWN_BLOCKERS = {
    "ip": ("IP Anda tidak kami kenali", "Provider menolak IP"),
    "signature": ("Signature Anda salah", "Kredensial sandbox ditolak"),
}
_UPDATE_SEQUENCE = itertools.count(1)


@dataclass
class SandboxConfig:
    telegram_token: str = field(repr=False)
    username: str
    api_key: str = field(repr=False)
    development_key: str = field(repr=False)
    sandbox_username: str = ""
    allow_production_username: bool = False
    proxy_url: str = ""

    @classmethod
    def from_env(cls, path: str | Path = ".env") -> "SandboxConfig":
        values: dict[str, str] = {}
        env_path = Path(path)
        if env_path.exists():
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
        for key in (
            "TELEGRAM_BOT_TOKEN",
            "DIGIFLAZZ_USERNAME",
            "DIGIFLAZZ_API_KEY",
            "DIGIFLAZZ_DEVELOPMENT_KEY",
            "DIGIFLAZZ_SANDBOX_USERNAME",
            "DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME",
            "DIGIFLAZZ_PROXY_URL",
        ):
            values.setdefault(key, os.environ.get(key, "").strip())
        return cls(
            telegram_token=values.get("TELEGRAM_BOT_TOKEN", ""),
            username=values.get("DIGIFLAZZ_USERNAME", ""),
            api_key=values.get("DIGIFLAZZ_API_KEY", ""),
            development_key=values.get("DIGIFLAZZ_DEVELOPMENT_KEY", ""),
            sandbox_username=values.get("DIGIFLAZZ_SANDBOX_USERNAME", ""),
            allow_production_username=(
                values.get("DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME", "").lower()
                == "true"
            ),
            proxy_url=values.get("DIGIFLAZZ_PROXY_URL", ""),
        )

    def secrets(self) -> tuple[str, ...]:
        return tuple(
            value
            for value in (
                self.telegram_token,
                self.api_key,
                self.development_key,
            )
            if value
        )


@dataclass
class PreflightResult:
    ready: bool
    blockers: list[str] = field(default_factory=list)


@dataclass
class ScenarioResult:
    name: str
    status: str
    detail: str
    steps: list[str] = field(default_factory=list)


@dataclass
class SandboxReport:
    results: list[ScenarioResult]
    secrets: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "results": [
                {
                    "name": item.name,
                    "status": item.status,
                    "detail": _redact(item.detail, self.secrets),
                    "steps": [_redact(step, self.secrets) for step in item.steps],
                }
                for item in self.results
            ]
        }


def preflight(config: SandboxConfig) -> PreflightResult:
    blockers: list[str] = []
    if not config.telegram_token:
        blockers.append("TELEGRAM_BOT_TOKEN belum diisi.")
    if not config.username:
        blockers.append("DIGIFLAZZ_USERNAME belum diisi.")
    if not config.api_key:
        blockers.append("DIGIFLAZZ_API_KEY belum diisi.")
    if not config.development_key:
        blockers.append("DIGIFLAZZ_DEVELOPMENT_KEY belum diisi.")
    if not config.sandbox_username and not config.allow_production_username:
        blockers.append(
            "DIGIFLAZZ_SANDBOX_USERNAME belum diisi dan override username "
            "production tidak diaktifkan; mode sandbox akan ditolak."
        )
    return PreflightResult(ready=not blockers, blockers=blockers)


def check_provider(provider: Any) -> list[str]:
    blockers: list[str] = []
    try:
        provider.balance()
    except Exception as error:
        blockers.append(_provider_blocker(error, "Cek saldo sandbox"))
    try:
        products = provider.price_list()
        if not products:
            blockers.append("Price list sandbox kosong.")
    except Exception as error:
        blockers.append(_provider_blocker(error, "Price list sandbox"))
    return blockers


def _provider_blocker(error: Exception, prefix: str) -> str:
    message = str(getattr(error, "reason", error))
    for needle, label in KNOWN_BLOCKERS.values():
        if needle.lower() in message.lower():
            if needle == "IP Anda tidak kami kenali":
                if "whitelist" in message.lower():
                    return f"{label}: {message}"
                ip = ""
                if "IP Anda tidak kami kenali:" in message:
                    ip = message.split("IP Anda tidak kami kenali:", 1)[1].strip().split()[0]
                action = (
                    f" Tambahkan IP {ip or '(lihat pesan provider)'} ke whitelist "
                    "IP akun Digiflazz (Buyer Area -> Pengaturan Koneksi API) atau "
                    "set DIGIFLAZZ_PROXY_URL ke proxy yang IP-nya sudah terdaftar."
                )
                return f"{label}: {message}{action}"
            return f"{label}: {message}"
    if isinstance(error, (OSError, TimeoutError)):
        return f"{prefix} gagal: koneksi provider bermasalah ({message})"
    return f"{prefix} gagal: {message}"


def _redact(text: str, secrets: Iterable[str]) -> str:
    result = str(text)
    for secret in secrets:
        if secret:
            result = result.replace(secret, "[REDACTED]")
    return result


class TelegramCapture:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str, dict[str, object] | None]] = []
        self.callbacks: list[str] = []

    def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, object] | None = None,
    ) -> None:
        self.sent.append((chat_id, text, reply_markup))

    def answer_callback_query(self, callback_query_id: str) -> None:
        self.callbacks.append(callback_query_id)

    def last_text(self) -> str:
        return self.sent[-1][1] if self.sent else ""

    def last_markup(self) -> dict[str, object]:
        return (self.sent[-1][2] if self.sent else None) or {}

    def callback_data(self) -> list[str]:
        return [
            str(button.get("callback_data", ""))
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]

    def labels(self) -> list[str]:
        return [
            str(button.get("text", ""))
            for row in self.last_markup().get("inline_keyboard", [])
            for button in row
        ]


class SandboxDriver:
    def __init__(
        self,
        provider: Any,
        *,
        chat_id: int = 990_001,
        directory: Path | None = None,
        mode: str = "sandbox",
    ) -> None:
        self._temporary = None
        if directory is None:
            self._temporary = tempfile.TemporaryDirectory()
            directory = Path(self._temporary.name)
        self.provider = provider
        self.store = SQLiteOrderStore(directory / "store.sqlite3")
        self.service = TelegramStoreService(provider, orders=self.store)
        self.service.testing = mode == "sandbox"
        self.capture = TelegramCapture()
        self.chat_id = chat_id
        self.bot = TelegramStoreBot(
            token="harness-token",
            service=self.service,
            bot_username="@hn_assistent_bot",
            send_message=self.capture.send_message,
            answer_callback_query=self.capture.answer_callback_query,
            update_offset_store=self.store,
            mode=mode,
        )
        self._update_id = next(_UPDATE_SEQUENCE)

    def close(self) -> None:
        self.store.close()
        if self._temporary is not None:
            self._temporary.cleanup()

    def send(self, text: str) -> None:
        self.bot.handle_update(
            {
                "update_id": self._update_id,
                "message": {"chat": {"id": self.chat_id}, "text": text},
            }
        )
        self._update_id += 1

    def click(self, data: str) -> None:
        self.bot.handle_update(
            {
                "update_id": self._update_id,
                "callback_query": {
                    "id": f"callback-{self._update_id}",
                    "data": data,
                    "message": {"chat": {"id": self.chat_id}},
                },
            }
        )
        self._update_id += 1


def _scenario_menu(driver: SandboxDriver) -> ScenarioResult:
    steps: list[str] = []
    driver.click("/start")
    labels = driver.capture.labels()
    steps.append(f"menu={labels}")
    if any("beli" in label.lower() for label in labels):
        return ScenarioResult("menu", "failed", "Menu masih menampilkan Beli.", steps)
    driver.click("/cekstatus")
    text = driver.capture.last_text()
    steps.append(f"status={text}")
    if "Saldo:" not in text:
        return ScenarioResult("menu", "failed", "Cek status tidak menampilkan saldo.", steps)
    return ScenarioResult(
        "menu",
        "ok",
        "Menu tampil tanpa tombol pembelian dan status menampilkan saldo.",
        steps,
    )


def _scenario_mode(driver: SandboxDriver) -> ScenarioResult:
    steps: list[str] = []
    driver.click("/mode")
    steps.append(f"initial={driver.capture.last_text()}")
    if "Mode saat ini: <b>Sandbox</b>" not in driver.capture.last_text():
        return ScenarioResult(
            "mode", "failed", "Mode awal harness bukan Sandbox.", steps
        )
    driver.click("/prod")
    steps.append(f"prod={driver.capture.last_text()}")
    if "Mode Production aktif" not in driver.capture.last_text():
        return ScenarioResult(
            "mode", "failed", "Perpindahan ke production gagal.", steps
        )
    driver.click("/sandbox")
    steps.append(f"sandbox={driver.capture.last_text()}")
    if "Mode Sandbox aktif" not in driver.capture.last_text():
        return ScenarioResult(
            "mode", "failed", "Perpindahan kembali ke sandbox gagal.", steps
        )
    return ScenarioResult(
        "mode", "ok", "Mode dapat berpindah production dan sandbox.", steps
    )


def _scenario_deposit(driver: SandboxDriver) -> ScenarioResult:
    steps: list[str] = []
    driver.click("/tambahsaldo")
    steps.append(f"menu={driver.capture.last_text()}")
    if "/isidaldo 200000" not in driver.capture.callback_data():
        return ScenarioResult(
            "deposit", "failed", "Menu Tambah Saldo tidak menampilkan nominal.", steps
        )
    driver.click("/isidaldo 200000")
    steps.append(f"nominal={driver.capture.last_text()}")
    if "/bank 200000 Flip" not in driver.capture.callback_data():
        return ScenarioResult(
            "deposit", "failed", "Pilihan bank sandbox tidak tampil.", steps
        )
    driver.click("/bank 200000 Flip")
    steps.append(f"bank={driver.capture.last_text()}")
    driver.send("Haidi")
    text = driver.capture.last_text()
    steps.append(f"ticket={text}")
    if "Tiket Deposit Dibuat" not in text:
        if "Deposit gagal dibuat" in text:
            detail = _provider_blocker(RuntimeError(text), "Deposit sandbox")
            return ScenarioResult("deposit", "blocked", detail, steps)
        return ScenarioResult(
            "deposit", "failed", "Tiket deposit tidak terbentuk.", steps
        )
    match = re.search(r"Berita transfer: <code>(.*?)</code>", text)
    if match is None:
        return ScenarioResult(
            "deposit", "failed", "Nomor tiket deposit tidak ditemukan.", steps
        )
    ticket_no = match.group(1)
    driver.click(f"/ceksaldo {ticket_no}")
    confirm = driver.capture.last_text()
    steps.append(f"confirm={confirm}")
    if "Saldo Belum Masuk" not in confirm and "Saldo Berhasil Ditambahkan" not in confirm:
        if "Cek saldo gagal" in confirm:
            return ScenarioResult(
                "deposit",
                "blocked",
                _provider_blocker(RuntimeError(confirm), "Konfirmasi saldo"),
                steps,
            )
        return ScenarioResult(
            "deposit", "failed", "Konfirmasi saldo tidak dikenali.", steps
        )
    return ScenarioResult(
        "deposit",
        "ok",
        "Tiket deposit dibuat dan konfirmasi saldo merespons.",
        steps,
    )


def _scenario_topup(driver: SandboxDriver) -> ScenarioResult:
    """Full journey: /start -> saldo -> produk -> tambah saldo -> saldo masuk."""
    steps: list[str] = []
    driver.click("/start")
    dashboard = driver.capture.last_text()
    steps.append(f"dashboard={dashboard}")
    if "MODE SANDBOX" not in dashboard:
        return ScenarioResult("topup", "failed", "Label MODE SANDBOX tidak tampil.", steps)
    if "<b>Saldo</b>" not in dashboard:
        return ScenarioResult("topup", "failed", "Info saldo tidak tampil di /start.", steps)
    if "<b>Pilih Produk</b>" not in dashboard:
        return ScenarioResult("topup", "failed", "Daftar produk tidak tampil di /start.", steps)
    if "<b>Saldo</b>" in dashboard and "<b>Pilih Produk</b>" in dashboard:
        if dashboard.index("<b>Saldo</b>") > dashboard.index("<b>Pilih Produk</b>"):
            return ScenarioResult(
                "topup", "failed", "Saldo harus tampil sebelum daftar produk.", steps
            )
    if any("beli" in label.lower() for label in driver.capture.labels()):
        return ScenarioResult("topup", "failed", "Menu Beli masih tampil.", steps)

    driver.click("/tambahsaldo")
    menu = driver.capture.last_text()
    steps.append(f"tambahsaldo={menu}")
    if "<b>Tambah Saldo</b>" not in menu or "Saldo saat ini:" not in menu:
        return ScenarioResult(
            "topup", "failed", "Menu Tambah Saldo tidak menampilkan saldo awal.", steps
        )
    if "/isidaldo 200000" not in driver.capture.callback_data():
        return ScenarioResult(
            "topup", "failed", "Pilihan nominal deposit tidak tampil.", steps
        )

    driver.click("/isidaldo 200000")
    steps.append(f"nominal={driver.capture.last_text()}")
    if "<b>Pilih Bank</b>" not in driver.capture.last_text():
        return ScenarioResult("topup", "failed", "Daftar bank tidak tampil.", steps)
    if "/bank 200000 Flip" not in driver.capture.callback_data():
        return ScenarioResult(
            "topup", "failed", "Bank sandbox Flip tidak tampil.", steps
        )

    driver.click("/bank 200000 Flip")
    steps.append(f"bank={driver.capture.last_text()}")
    if "Kirim nama pemilik rekening." not in driver.capture.last_text():
        return ScenarioResult(
            "topup", "failed", "Bot tidak meminta nama pemilik rekening.", steps
        )

    driver.send("Haidi")
    ticket_text = driver.capture.last_text()
    steps.append(f"ticket={ticket_text}")
    if "Tiket Deposit Dibuat" not in ticket_text:
        if "Deposit gagal dibuat" in ticket_text:
            return ScenarioResult(
                "topup",
                "blocked",
                _provider_blocker(RuntimeError(ticket_text), "Deposit sandbox"),
                steps,
            )
        return ScenarioResult("topup", "failed", "Tiket deposit tidak terbentuk.", steps)
    match = re.search(r"Berita transfer: <code>(.*?)</code>", ticket_text)
    if match is None:
        return ScenarioResult(
            "topup", "failed", "Nomor tiket deposit tidak ditemukan.", steps
        )
    ticket_no = match.group(1)
    labels = driver.capture.labels()
    if "Cek Saldo Masuk" not in labels:
        return ScenarioResult(
            "topup", "failed", "Tombol Cek Saldo Masuk tidak ada di tiket.", steps
        )
    if "Menu Utama" not in labels:
        return ScenarioResult(
            "topup", "failed", "Tiket tidak punya jalan keluar ke Menu Utama.", steps
        )

    driver.click(f"/ceksaldo {ticket_no}")
    pending = driver.capture.last_text()
    steps.append(f"check-before={pending}")
    if "Saldo Belum Masuk" in pending:
        if "Cek Saldo Masuk" not in driver.capture.labels():
            return ScenarioResult(
                "topup",
                "failed",
                "Layar Saldo Belum Masuk kehilangan tombol coba lagi.",
                steps,
            )
        credit = getattr(driver.provider, "balance_value", None)
        if credit is None:
            return ScenarioResult(
                "topup",
                "blocked",
                "Provider nyata tidak menyediakan simulasi saldo masuk; "
                "konfirmasi sukses diuji dengan provider deterministik.",
                steps,
            )
        driver.provider.balance_value = int(credit) + 200_000
    elif "Saldo Berhasil Ditambahkan" not in pending:
        if "Cek saldo gagal" in pending:
            return ScenarioResult(
                "topup",
                "blocked",
                _provider_blocker(RuntimeError(pending), "Konfirmasi saldo"),
                steps,
            )
        return ScenarioResult(
            "topup", "failed", "Konfirmasi saldo tidak dikenali.", steps
        )

    driver.click(f"/ceksaldo {ticket_no}")
    success = driver.capture.last_text()
    steps.append(f"check-after={success}")
    if "Saldo Berhasil Ditambahkan" not in success:
        return ScenarioResult(
            "topup", "failed", "Saldo tidak terkonfirmasi setelah dana masuk.", steps
        )
    if "Rp 200.000" not in success:
        return ScenarioResult(
            "topup", "failed", "Nominal deposit tidak tampil di konfirmasi.", steps
        )
    success_labels = driver.capture.labels()
    for expected in ("Daftar Produk", "Tambah Saldo Lagi", "Menu Utama"):
        if expected not in success_labels:
            return ScenarioResult(
                "topup", "failed", f"Konfirmasi sukses tidak menampilkan {expected}.", steps
            )

    driver.click("/start")
    final = driver.capture.last_text()
    steps.append(f"dashboard-after={final}")
    if "<b>Saldo</b>" not in final:
        return ScenarioResult(
            "topup", "failed", "Info saldo hilang setelah top-up.", steps
        )
    saldo_section = final.split("<b>Saldo</b>", 1)[1].split("<b>Pilih Produk</b>", 1)[0]
    if "Rp 0" == saldo_section.strip().replace("<code>", "").replace("</code>", ""):
        return ScenarioResult(
            "topup", "failed", "Saldo di dashboard tidak bertambah.", steps
        )
    if "<b>Pilih Produk</b>" not in final:
        return ScenarioResult(
            "topup", "failed", "Daftar produk hilang setelah top-up.", steps
        )
    return ScenarioResult(
        "topup",
        "ok",
        "Alur /start -> Tambah Saldo -> tiket -> saldo masuk -> info saldo berhasil.",
        steps,
    )

def _scenario_purchase(
    driver: SandboxDriver,
    *,
    status_attempts: int = 1,
    status_delay: float = 0.0,
) -> ScenarioResult:
    steps: list[str] = []
    driver.click("/produk")
    text = driver.capture.last_text()
    steps.append(f"products={text}")
    if "Daftar produk gagal dimuat" in text:
        return ScenarioResult(
            "purchase",
            "blocked",
            _provider_blocker(RuntimeError(text), "Price list sandbox"),
            steps,
        )
    if "Daftar Produk" not in text:
        return ScenarioResult(
            "purchase", "failed", "Daftar produk tidak tampil.", steps
        )
    driver.send("1")
    steps.append(f"selected={driver.capture.last_text()}")
    if "Produk dipilih" not in driver.capture.last_text():
        return ScenarioResult(
            "purchase", "failed", "Produk pertama tidak bisa dipilih.", steps
        )
    product = driver.bot._selected_products.get(driver.chat_id, {})
    customer_no = _customer_for_product(product)
    steps.append(f"customer_no={customer_no}")
    driver.send(customer_no)
    text = driver.capture.last_text()
    steps.append(f"order={text}")
    if "Pesanan Dibuat" not in text:
        if "Pesanan gagal" in text:
            return ScenarioResult(
                "purchase",
                "blocked",
                _provider_blocker(RuntimeError(text), "Pembuatan pesanan"),
                steps,
            )
        return ScenarioResult(
            "purchase", "failed", "Pesanan tidak terbentuk.", steps
        )
    match = re.search(r"Invoice: <code>(.*?)</code>", text)
    if match is None:
        return ScenarioResult(
            "purchase", "failed", "Invoice pesanan tidak ditemukan.", steps
        )
    invoice = match.group(1)
    for attempt in range(max(1, status_attempts)):
        driver.click(f"/status {invoice}")
        status_text = driver.capture.last_text()
        steps.append(f"status-{attempt + 1}={status_text}")
        if "Status: <b>Sukses</b>" in status_text or "Status: <b>Gagal</b>" in status_text:
            return ScenarioResult(
                "purchase",
                "ok",
                f"Pesanan {invoice} mencapai status akhir.",
                steps,
            )
        if attempt + 1 < status_attempts:
            time.sleep(max(0.0, status_delay))
    return ScenarioResult(
        "purchase",
        "blocked",
        f"Pesanan {invoice} masih Pending setelah {status_attempts} pemeriksaan.",
        steps,
    )


def _customer_for_product(product: dict[str, object]) -> str:
    category = str(product.get("category", "")).lower()
    if "game" in category:
        return "1234567890"
    if "pdam" in category or "air" in category:
        return "1013226"
    if "e-money" in category or "emoney" in category:
        return "082100000001"
    if "tv" in category:
        return "127246500101"
    if "gas" in category:
        return "0110014601"
    if "pln" in category or "listrik" in category:
        return "530000000001"
    return "081234554320"


def run_sandbox_flow(
    config: SandboxConfig,
    *,
    provider: Any | None = None,
    scenarios: Iterable[str] | None = None,
    status_attempts: int = 1,
    status_delay: float = 0.0,
    directory: Path | None = None,
) -> SandboxReport:
    selected = list(scenarios or ("menu", "deposit", "purchase"))
    owned_temporary = None
    if directory is None:
        owned_temporary = tempfile.TemporaryDirectory()
        directory = Path(owned_temporary.name)
    if provider is None:
        provider = DigiflazzClient(
            config.username,
            config.api_key,
            development_key=config.development_key,
            sandbox_username=config.sandbox_username or None,
            allow_production_username_for_sandbox=config.allow_production_username,
            proxy_url=config.proxy_url or None,
        )
        provider.set_mode("sandbox")
    results: list[ScenarioResult] = []
    try:
        for name in selected:
            scenario_directory = Path(
                tempfile.mkdtemp(prefix=f"telegram-e2e-{name}-", dir=directory)
            )
            driver = SandboxDriver(provider, directory=scenario_directory)
            try:
                if name == "menu":
                    results.append(_scenario_menu(driver))
                elif name == "mode":
                    results.append(_scenario_mode(driver))
                elif name == "deposit":
                    results.append(_scenario_deposit(driver))
                elif name == "topup":
                    results.append(_scenario_topup(driver))
                elif name == "purchase":
                    results.append(
                        _scenario_purchase(
                            driver,
                            status_attempts=status_attempts,
                            status_delay=status_delay,
                        )
                    )
                else:
                    results.append(
                        ScenarioResult(name, "failed", "Skenario tidak dikenal.")
                    )
            except Exception as error:
                results.append(
                    ScenarioResult(name, "failed", f"Harness error: {error}")
                )
            finally:
                driver.close()
    finally:
        if owned_temporary is not None:
            owned_temporary.cleanup()
    return SandboxReport(results=results, secrets=config.secrets())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E2E real sandbox Telegram Store")
    parser.add_argument("--env", default=".env")
    parser.add_argument(
        "--scenario",
        action="append",
        choices=("menu", "mode", "deposit", "topup", "purchase"),
        dest="scenarios",
    )
    parser.add_argument("--status-attempts", type=int, default=3)
    parser.add_argument("--status-delay", type=float, default=3.0)
    args = parser.parse_args(argv)

    config = SandboxConfig.from_env(args.env)
    ready = preflight(config)
    if not ready.ready:
        print(json.dumps({"ready": False, "blockers": ready.blockers}, indent=2))
        return 2

    provider = DigiflazzClient(
        config.username,
        config.api_key,
        development_key=config.development_key,
        sandbox_username=config.sandbox_username,
        allow_production_username_for_sandbox=config.allow_production_username,
        proxy_url=config.proxy_url or None,
    )
    provider.set_mode("sandbox")
    provider_blockers = check_provider(provider)
    report = run_sandbox_flow(
        config,
        provider=provider,
        scenarios=args.scenarios,
        status_attempts=args.status_attempts,
        status_delay=args.status_delay,
    )
    print(
        json.dumps(
            {
                "preflight": [
                    _redact(blocker, config.secrets())
                    for blocker in provider_blockers
                ],
                **report.to_dict(),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if all(item.status == "ok" for item in report.results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
