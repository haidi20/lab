from __future__ import annotations

import hashlib


def sign_for(username: str, key: str, ref_id: str) -> str:
    return hashlib.md5(f"{username}{key}{ref_id}".encode()).hexdigest()


def product(
    sku: str,
    name: str,
    category: str = "Pulsa",
    brand: str = "TELKOMSEL",
    price: int = 10_000,
    buyer_status: bool = True,
    seller_status: bool = True,
) -> dict[str, object]:
    return {
        "buyer_sku_code": sku,
        "product_name": name,
        "category": category,
        "brand": brand,
        "seller_name": "Digiflazz",
        "price": price,
        "buyer_product_status": buyer_status,
        "seller_product_status": seller_status,
    }


class ScriptedProvider:
    def __init__(
        self,
        results: list[object] | None = None,
        balance: int = 1_000_000,
        status_response: object | None = None,
        prices: dict[str, int] | None = None,
    ) -> None:
        self.results = list(results) if results else [[]]
        self.calls: list[str | None] = []
        self.balance_value = balance
        self.status_response = status_response
        self.prices = prices or {}
        self.created: list[dict[str, object]] = []
        self.status_calls = 0

    def price_list(self, code: str | None = None) -> list[dict[str, object]]:
        self.calls.append(code)
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        items = [dict(item) for item in result]
        if code:
            items = [item for item in items if item.get("buyer_sku_code") == code]
        return items

    def balance(self) -> int:
        return self.balance_value

    def create_transaction(
        self,
        buyer_sku_code: str,
        customer_no: str,
        ref_id: str,
        testing: bool = False,
    ) -> dict[str, object]:
        self.created.append(
            {
                "sku": buyer_sku_code,
                "customer_no": customer_no,
                "ref_id": ref_id,
                "testing": testing,
            }
        )
        return {
            "price": self.prices.get(buyer_sku_code, 10_000),
            "status": "Pending",
            "message": "Pesanan diterima",
        }

    def transaction_status(self, buyer_sku_code: str, customer_no: str, ref_id: str) -> dict[str, object]:
        self.status_calls += 1
        if isinstance(self.status_response, Exception):
            raise self.status_response
        return dict(self.status_response or {})
