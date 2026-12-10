from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from typing import Callable

Transport = Callable[[str, str, dict[str, object]], dict[str, object]]

class ApiError(RuntimeError):
    """Provider/API failure with metadata needed to throttle retries."""

    def __init__(
        self,
        message: str,
        *,
        error_code: int | None = None,
        retry_after: float | None = None,
        payload: object | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.retry_after = retry_after
        self.payload = payload

    @classmethod
    def from_payload(cls, payload: dict[str, object], fallback_code: int | None = None) -> "ApiError":
        raw_code = payload.get("error_code", fallback_code)
        try:
            error_code = int(raw_code) if raw_code is not None else None
        except (TypeError, ValueError):
            error_code = fallback_code
        parameters = payload.get("parameters")
        raw_retry = parameters.get("retry_after") if isinstance(parameters, dict) else None
        try:
            retry_after = float(raw_retry) if raw_retry is not None else None
        except (TypeError, ValueError):
            retry_after = None
        description = str(payload.get("description") or payload.get("message") or "API request failed")
        message = description
        if error_code is not None and str(error_code) not in description:
            message = f"{description} (HTTP {error_code})"
        return cls(message, error_code=error_code, retry_after=retry_after, payload=payload)


class DigiflazzClient:
    def __init__(
        self,
        username: str,
        api_key: str,
        base_url: str = "https://api.digiflazz.com",
        transport: Transport | None = None,
        development_key: str | None = None,
        sandbox_username: str | None = None,
        timeout: float = 30,
        allow_production_username_for_sandbox: bool = False,
        proxy_url: str | None = None,
        environ: dict[str, str] | None = None,
    ) -> None:
        self.username = username
        self.production_username = username
        if allow_production_username_for_sandbox is None:
            allow_production_username_for_sandbox = (
                __import__("os").environ.get("DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME", "false").lower()
                == "true"
            )
        self._allow_production_username_for_sandbox = allow_production_username_for_sandbox
        self._sandbox_username_explicit = bool(sandbox_username)
        self.sandbox_username = sandbox_username or username
        self.production_key = api_key
        self.development_key = development_key
        self.api_key = api_key
        self.mode = "prod"
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # IP publik mesin dev sering berubah dan tidak ada di whitelist
        # Digiflazz (rc=45). Set DIGIFLAZZ_PROXY_URL ke proxy yang IP-nya
        # sudah terdaftar agar request keluar dari IP yang dikenali.
        env = os.environ if environ is None else environ
        self.proxy_url = (proxy_url or env.get("DIGIFLAZZ_PROXY_URL", "")).strip() or None
        self.transport = transport or self._http_transport

    def set_mode(self, mode: str, *, allow_production_username: bool | None = None) -> None:
        if mode == "prod":
            self.api_key = self.production_key
            self.username = self.production_username
            self.mode = "prod"
            return
        if not self.development_key:
            raise RuntimeError("Kredensial sandbox Digiflazz belum diisi (DIGIFLAZZ_DEVELOPMENT_KEY)")
        if allow_production_username is None:
            allow_production_username = (
                self._allow_production_username_for_sandbox
                or __import__("os").environ.get("DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME", "false").lower() == "true"
            )
        if not self._sandbox_username_explicit and not allow_production_username:
            raise RuntimeError(
                "Username sandbox Digiflazz belum diisi (DIGIFLAZZ_SANDBOX_USERNAME). "
                "Isi username akun sandbox; sandbox tidak memakai username production secara otomatis."
            )
        if not self._sandbox_username_explicit:
            self.sandbox_username = self.production_username
        self.api_key = self.development_key
        self.username = self.sandbox_username
        self.mode = "sandbox"

    def build_opener(self) -> urllib.request.OpenerDirector:
        """Opener HTTP, lewat proxy bila DIGIFLAZZ_PROXY_URL diisi."""
        if self.proxy_url:
            handler = urllib.request.ProxyHandler(
                {"http": self.proxy_url, "https": self.proxy_url}
            )
            return urllib.request.build_opener(handler)
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _http_transport(self, method: str, url: str, payload: dict[str, object]) -> dict[str, object]:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with self.build_opener().open(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except TimeoutError:
            raise RuntimeError("Digiflazz tidak merespons. Coba lagi beberapa saat.")
        except urllib.error.HTTPError as error:
            return json.loads(error.read().decode("utf-8"))
        except OSError as error:
            raise ApiError(f"Koneksi Digiflazz gagal: {error}") from error

    def _sign(self, action: str) -> str:
        return hashlib.md5(f"{self.username}{self.api_key}{action}".encode()).hexdigest()

    @staticmethod
    def annotate_ip_blocker(data: dict[str, object]) -> dict[str, object]:
        """Add an actionable hint when Digiflazz rejects the caller's IP.

        rc=45 means the request signature was accepted but the public IP is
        not registered in the Digiflazz dashboard. The API only exposes that
        IP inside the message, so surface it with the exact fix step instead
        of making the operator guess.
        """
        message = str(data.get("message") or "")
        if "IP Anda tidak kami kenali" not in message:
            return data
        ip = ""
        marker = "IP Anda tidak kami kenali:"
        if marker in message:
            ip = message.split(marker, 1)[1].strip().split()[0] if message.split(marker, 1)[1].strip() else ""
        hint = (
            "Signature diterima, tetapi IP publik mesin ini belum terdaftar. "
            f"Tambahkan IP {ip or '(lihat pesan provider)'} ke whitelist IP "
            "akun Digiflazz (Buyer Area -> Pengaturan Koneksi API), lalu ulangi."
        )
        data = dict(data)
        data["ip_whitelist_hint"] = hint
        return data

    def _invoke(self, method: str, url: str, payload: dict[str, object]) -> dict[str, object]:
        try:
            return self.transport(method, url, payload)
        except TimeoutError:
            raise RuntimeError("Digiflazz tidak merespons. Coba lagi beberapa saat.")

    def balance(self) -> int:
        response = self._invoke(
            "POST",
            f"{self.base_url}/v1/cek-saldo",
            {"cmd": "deposit", "username": self.username, "sign": self._sign("depo")},
        )
        data = response.get("data")
        if not isinstance(data, dict):
            raise ApiError("Respons saldo Digiflazz tidak valid.", payload=response)
        rc = str(data.get("rc", "00"))
        if rc not in {"00", "0"}:
            annotated = self.annotate_ip_blocker(data)
            message = str(
                annotated.get("message") or f"Digiflazz menolak cek saldo (rc {rc})."
            )
            hint = annotated.get("ip_whitelist_hint")
            if hint:
                message = f"{message}\n\n{hint}"
            raise ApiError(
                message,
                error_code=int(rc) if rc.isdigit() else None,
                payload=annotated,
            )
        if data.get("deposit") is None:
            raise ApiError("Saldo Digiflazz tidak ditemukan pada respons.", payload=data)
        try:
            return int(data.get("deposit"))
        except (TypeError, ValueError) as error:
            raise ApiError("Saldo Digiflazz pada respons bukan angka.", payload=data) from error

    def create_deposit(self, amount: int, bank: str, owner_name: str) -> dict[str, object]:
        response = self._invoke(
            "POST",
            f"{self.base_url}/v1/deposit",
            {
                "username": self.username,
                "amount": amount,
                "bank": bank,
                "owner_name": owner_name,
                "sign": self._sign("deposit"),
            },
        )
        data = response.get("data", response)
        if isinstance(data, dict):
            return self.annotate_ip_blocker(data)
        return dict(response)

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        # Endpoint price-list tidak menerima development key: memakai kredensial
        # sandbox di sini selalu ditolak rc=41 "Signature Anda salah" (diverifikasi
        # live 2026-12-11). Katalog produk tetap diambil dengan akun production,
        # sementara cek saldo/deposit/transaksi tetap memakai kredensial sandbox.
        # Validasi lebih awal supaya konfigurasi kosong tidak berubah menjadi
        # pesan rc=41 yang menyesatkan.
        if not self.production_username:
            raise RuntimeError(
                "Kredensial price-list Digiflazz belum diisi: set DIGIFLAZZ_USERNAME."
            )
        if not self.production_key:
            raise RuntimeError(
                "Kredensial price-list Digiflazz belum diisi: set DIGIFLAZZ_API_KEY."
            )
        catalog_sign = hashlib.md5(
            f"{self.production_username}{self.production_key}pricelist".encode()
        ).hexdigest()
        payload: dict[str, object] = {
            "cmd": "prepaid",
            "username": self.production_username,
            "sign": catalog_sign,
        }
        if code:
            payload["code"] = code
        response = self._invoke("POST", f"{self.base_url}/v1/price-list", payload)
        data = response.get("data")
        if isinstance(data, dict):
            codestr = str(data.get("rc", ""))
            raise ApiError(
                str(data.get("message") or "Digiflazz menolak permintaan daftar harga."),
                error_code=int(codestr) if codestr.isdigit() else None,
                payload=data,
            )
        if data is None:
            return []
        if not isinstance(data, list):
            raise ApiError("Respons daftar harga Digiflazz tidak valid.", payload=response)
        return data

    def create_transaction(
        self,
        buyer_sku_code: str,
        customer_no: str,
        ref_id: str,
        testing: bool = False,
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "username": self.username,
            "buyer_sku_code": buyer_sku_code,
            "customer_no": customer_no,
            "ref_id": ref_id,
            "sign": self._sign(ref_id),
        }
        if testing:
            payload["testing"] = True
        response = self._invoke("POST", f"{self.base_url}/v1/transaction", payload)
        data = response.get("data", response)
        if isinstance(data, dict):
            return self.annotate_ip_blocker(data)
        return dict(response)

    def transaction_status(
        self,
        buyer_sku_code: str,
        customer_no: str,
        ref_id: str,
    ) -> dict[str, object]:
        # Cek status prepaid Digiflazz = kirim ulang transaksi yang sama
        # (ref_id sama, tanpa "cmd") dan sign md5(username+key+ref_id).
        # Salt "status" ditolak rc=41 "Signature Anda salah" (diverifikasi
        # live 2026-12-11 terhadap api.digiflazz.com/v1/transaction).
        payload = {
            "username": self.username,
            "buyer_sku_code": buyer_sku_code,
            "customer_no": customer_no,
            "ref_id": ref_id,
            "sign": self._sign(ref_id),
        }
        response = self._invoke("POST", f"{self.base_url}/v1/transaction", payload)
        data = response.get("data", response)
        if isinstance(data, dict):
            return self.annotate_ip_blocker(data)
        return dict(response)
