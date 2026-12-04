from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from typing import Callable

Transport = Callable[[str, str, dict[str, object]], dict[str, object]]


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
    ) -> None:
        self.username = username
        self.production_username = username
        self.sandbox_username = sandbox_username or username
        self.production_key = api_key
        self.development_key = development_key
        self.api_key = api_key
        self.mode = "prod"
        self.base_url = base_url.rstrip("/")
        self.transport = transport or self._http_transport
        self.timeout = timeout

    def set_mode(self, mode: str) -> None:
        if mode == "prod":
            self.api_key = self.production_key
            self.username = self.production_username
            self.mode = "prod"
            return
        if not self.development_key:
            raise RuntimeError("Kredensial sandbox Digiflazz belum diisi (DIGIFLAZZ_DEVELOPMENT_KEY)")
        self.api_key = self.development_key
        self.username = self.sandbox_username
        self.mode = "sandbox"

    def _http_transport(self, method: str, url: str, payload: dict[str, object]) -> dict[str, object]:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except TimeoutError:
            raise RuntimeError("Digiflazz tidak merespons. Coba lagi beberapa saat.")
        except urllib.error.HTTPError as error:
            return json.loads(error.read().decode("utf-8"))

    def _sign(self, action: str) -> str:
        return hashlib.md5(f"{self.username}{self.api_key}{action}".encode()).hexdigest()

    def _invoke(self, method: str, url: str, payload: dict[str, object]) -> dict[str, object]:
        try:
            return self.transport(method, url, payload)
        except TimeoutError:
            raise RuntimeError("Digiflazz tidak merespons. Coba lagi beberapa saat.")

    def balance(self) -> int:
        response = self._invoke(
            "POST",
            f"{self.base_url}/v1/cek-saldo",
            {"cmd": "deposit", "username": self.username, "sign": self._sign("deposit")},
        )
        data = response.get("data", {})
        return int(data.get("deposit", 0)) if isinstance(data, dict) else 0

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
        return data if isinstance(data, dict) else dict(response)

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        payload: dict[str, object] = {
            "cmd": "prepaid",
            "username": self.username,
            "sign": self._sign("pricelist"),
        }
        if code:
            payload["code"] = code
        response = self._invoke("POST", f"{self.base_url}/v1/price-list", payload)
        data = response.get("data", [])
        if isinstance(data, dict):
            raise RuntimeError(str(data.get("message") or "Digiflazz menolak permintaan daftar harga."))
        return data if isinstance(data, list) else []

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
        return data if isinstance(data, dict) else dict(response)

    def transaction_status(
        self,
        buyer_sku_code: str,
        customer_no: str,
        ref_id: str,
    ) -> dict[str, object]:
        payload = {
            "cmd": "status",
            "username": self.username,
            "buyer_sku_code": buyer_sku_code,
            "customer_no": customer_no,
            "ref_id": ref_id,
            "sign": self._sign("status"),
        }
        response = self._invoke("POST", f"{self.base_url}/v1/transaction", payload)
        data = response.get("data", response)
        return data if isinstance(data, dict) else dict(response)
