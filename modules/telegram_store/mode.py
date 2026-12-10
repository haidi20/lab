from __future__ import annotations

"""Utilitas ganti mode bot Telegram antara sandbox dan production.

Pemakaian:
    python -m modules.telegram_store.mode            # lihat mode aktif
    python -m modules.telegram_store.mode sandbox    # pindah ke sandbox
    python -m modules.telegram_store.mode prod       # pindah ke production

Perintah ini hanya menulis ``DIGIFLAZZ_TESTING`` di ``.env`` lalu meminta
bot yang sedang berjalan melakukan reload lewat marker
``modules/telegram_store/data/reload.request``. Supervisor akan menyalakan
ulang bot sehingga mode baru benar-benar dipakai (bukan hanya di memori).
"""

import os
import sys
import time
from pathlib import Path
from typing import Callable

from .runtime import DEFAULT_RELOAD_PATH, request_reload, reload_requested

DEFAULT_ENV_PATH = Path(".env")
DEFAULT_LOG_PATH = Path("modules/telegram_store/logs/bot.log")
MODES = ("sandbox", "prod")
MODE_KEY = "DIGIFLAZZ_TESTING"
RELOAD_WAIT_SECONDS = 40.0


class ModeConfigError(ValueError):
    """Konfigurasi .env tidak cukup untuk mode yang diminta."""


def _env_values(path: str | Path) -> dict[str, str]:
    values: dict[str, str] = {}
    env_path = Path(path)
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def read_env_value(path: str | Path, key: str) -> str | None:
    """Baca satu nilai dari file .env tanpa memakai os.environ."""
    return _env_values(path).get(key)


def read_env_mode(path: str | Path = DEFAULT_ENV_PATH) -> str:
    value = read_env_value(path, MODE_KEY)
    return "sandbox" if str(value).lower() == "true" else "prod"


def update_env_mode(path: str | Path, mode: str) -> Path:
    """Tulis mode ke .env, pertahankan komentar dan baris lain."""
    if mode not in MODES:
        raise ModeConfigError(
            f"Mode tidak dikenal: {mode!r}. Gunakan 'sandbox' atau 'prod'."
        )
    env_path = Path(path)
    new_line = f"{MODE_KEY}={'true' if mode == 'sandbox' else 'false'}"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    output: list[str] = []
    replaced = False
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key == MODE_KEY:
                if replaced:
                    continue
                output.append(new_line)
                replaced = True
                continue
        output.append(line)
    if not replaced:
        output.append(new_line)
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(output) + "\n", encoding="utf-8")
    return env_path


def _require(values: dict[str, str], key: str, mode: str) -> str:
    value = values.get(key, "")
    if not value:
        raise ModeConfigError(
            f"Mode {mode} membutuhkan {key} di .env (nilai masih kosong)."
        )
    return value


def switch_mode(
    env_path: str | Path = DEFAULT_ENV_PATH,
    mode: str = "sandbox",
    confirm: Callable[[str], bool] | None = None,
) -> bool:
    """Validasi kredensial lalu tulis mode baru. Return False bila dibatalkan."""
    if mode not in MODES:
        raise ModeConfigError(
            f"Mode tidak dikenal: {mode!r}. Gunakan 'sandbox' atau 'prod'."
        )
    values = _env_values(env_path)
    if mode == "sandbox":
        _require(values, "DIGIFLAZZ_DEVELOPMENT_KEY", "sandbox")
        allow_production = (
            values.get("DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME", "").lower()
            == "true"
        )
        if not values.get("DIGIFLAZZ_SANDBOX_USERNAME") and not allow_production:
            raise ModeConfigError(
                "Mode sandbox membutuhkan DIGIFLAZZ_SANDBOX_USERNAME di .env "
                "(atau DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME=true)."
            )
    else:
        _require(values, "DIGIFLAZZ_API_KEY", "prod")
        _require(values, "DIGIFLAZZ_USERNAME", "prod")
        if confirm is not None:
            approved = confirm(
                "Mode production memakai dana nyata. Lanjutkan? [y/N] "
            )
            if not approved:
                return False
    update_env_mode(env_path, mode)
    return True


def wait_for_bot_mode(
    log_path: str | Path = DEFAULT_LOG_PATH,
    mode: str = "sandbox",
    timeout: float = RELOAD_WAIT_SECONDS,
    offset: int = 0,
    poll_interval: float = 0.25,
) -> bool:
    """Tunggu baris ``bot mode=<mode>`` baru muncul di log bot."""
    path = Path(log_path)
    deadline = time.monotonic() + max(timeout, 0.0)
    while time.monotonic() <= deadline:
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                handle.seek(offset)
                chunk = handle.read()
        except OSError:
            chunk = ""
        if f"bot mode={mode}" in chunk:
            return True
        if time.monotonic() >= deadline:
            break
        time.sleep(max(poll_interval, 0.01))
    return False


def _mask(value: str) -> str:
    if not value:
        return "<kosong>"
    if len(value) <= 4:
        return "*" * len(value)
    return f"{value[:2]}{'*' * (len(value) - 4)}{value[-2:]}"


def _status_lines(env_path: Path) -> list[str]:
    values = _env_values(env_path)
    mode = read_env_mode(env_path)
    sandbox_ready = bool(values.get("DIGIFLAZZ_DEVELOPMENT_KEY")) and bool(
        values.get("DIGIFLAZZ_SANDBOX_USERNAME")
        or values.get("DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME", "").lower()
        == "true"
    )
    prod_ready = bool(values.get("DIGIFLAZZ_USERNAME")) and bool(
        values.get("DIGIFLAZZ_API_KEY")
    )
    return [
        f"File .env        : {env_path}",
        f"Mode aktif       : {mode}",
        f"{MODE_KEY}={'true' if mode == 'sandbox' else 'false'}",
        f"Kredensial sandbox: {'siap' if sandbox_ready else 'belum lengkap'}",
        f"Kredensial prod   : {'siap' if prod_ready else 'belum lengkap'}",
        f"Token bot        : {_mask(values.get('TELEGRAM_BOT_TOKEN', ''))}",
    ]


def main(
    argv: list[str] | None = None,
    env_path: str | Path = DEFAULT_ENV_PATH,
    reload_path: str | Path = DEFAULT_RELOAD_PATH,
    log_path: str | Path = DEFAULT_LOG_PATH,
    confirm: Callable[[str], bool] | None = None,
    wait: bool = True,
    timeout: float = RELOAD_WAIT_SECONDS,
) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    env = Path(env_path)
    command = args[0].lower() if args else "status"

    if command in {"status", "-s", "--status"}:
        for line in _status_lines(env):
            print(line)
        return 0

    if command not in MODES:
        print(
            f"Perintah tidak dikenal: {command}\n"
            "Gunakan: python -m modules.telegram_store.mode [status|sandbox|prod]",
            file=sys.stderr,
        )
        return 2

    try:
        switched = switch_mode(env, command, confirm=confirm)
    except ModeConfigError as error:
        print(f"Gagal mengganti mode: {error}", file=sys.stderr)
        return 1
    if not switched:
        print("Dibatalkan. Mode tidak berubah.")
        return 1

    offset = 0
    log = Path(log_path)
    try:
        offset = log.stat().st_size
    except OSError:
        offset = 0

    marker = request_reload(reload_path, note=command)
    print(f"Mode di .env sekarang: {command}")
    print(f"Permintaan reload ditulis ke: {marker}")
    print(
        "Bot akan restart otomatis lewat supervisor (maksimal ~35 detik "
        "karena siklus polling)."
    )
    if not wait:
        return 0

    print(f"Menunggu bot restart dengan mode={command} ...")
    if wait_for_bot_mode(log, command, timeout=timeout, offset=offset):
        print(f"OK: bot sudah berjalan dengan mode={command}.")
        return 0
    print(
        "PERINGATAN: belum terlihat baris 'bot mode="
        f"{command}' di log dalam {timeout:.0f} detik.\n"
        "Pastikan supervisor berjalan: python -m modules.telegram_store.supervisor",
        file=sys.stderr,
    )
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
