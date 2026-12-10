from __future__ import annotations

import re
import threading
import time
import uuid
from typing import Any

from .client import ApiError
from .store import SQLiteOrderStore
from .catalog import SQLiteProductCatalog
from .webhook import verify_digiflazz_signature



class InMemoryOrderStore:
    def __init__(self) -> None:
        self._orders: dict[str, dict[str, object]] = {}
        self._ledger: dict[str, list[dict[str, object]]] = {}

    def save(self, order: dict[str, object]) -> None:
        self._orders[str(order["invoice"])] = dict(order)

    def find(self, invoice: str) -> dict[str, object]:
        if invoice not in self._orders:
            raise KeyError(f"Invoice tidak ditemukan: {invoice}")
        return dict(self._orders[invoice])

    def find_all(self) -> list[dict[str, object]]:
        return [dict(order) for order in self._orders.values()]

    def record_ledger(self, invoice: str, event_type: str, amount: int) -> bool:
        records = self._ledger.setdefault(invoice, [])
        if any(entry["event_type"] == event_type for entry in records):
            return False
        records.append({"invoice": invoice, "event_type": event_type, "amount": amount})
        return True

    def ledger_entries(self, invoice: str) -> list[dict[str, object]]:
        return [dict(entry) for entry in self._ledger.get(invoice, [])]


class TelegramStoreService:
    BLOCKED_MOBILE_BRANDS = {
        "axis",
        "indosat",
        "im3",
        "oopcare",
        "smartfren",
        "three",
        "tri",
        "xl",
        "xl axiata",
    }
    PPN_PERCENT = 11.0
    BLOCKED_SKUS = {"kvision180d", "kvision30d", "ml10"}
    MAX_CUSTOMER_NUMBER_LENGTH = 32
    ORDER_DEDUPE_SECONDS = 120.0
    FINAL_STATUSES = {"Sukses", "Gagal"}
    # A failed order refunds the price back to Digiflazz balance.
    REFUNDED_STATUS = "Gagal"
    # rc yang berarti request ditolak sebelum transaksi diproses provider.
    # 41 = signature salah, 45 = IP belum di-whitelist.
    REJECTED_RC = {"41", "45"}
    MOBILE_NUMBER = re.compile(r"^08\d{8,11}$")
    GAME_ID = re.compile(r"^\d{6,20}$")
    ACCOUNT_NUMBER = re.compile(r"^\d{1,32}$")

    def __init__(
        self,
        digiflazz: Any,
        markup_percent: float = 0,
        orders: InMemoryOrderStore | None = None,
        testing: bool = False,
        digiflazz_username: str = "",
        digiflazz_api_key: str = "",
        catalog: SQLiteProductCatalog | None = None,
    ) -> None:
        self.digiflazz = digiflazz
        self.markup_percent = markup_percent
        self.orders = orders or InMemoryOrderStore()
        self.testing = testing
        self.digiflazz_username = digiflazz_username
        self.digiflazz_api_key = digiflazz_api_key
        self.catalog = catalog
        self._webhook_locks: dict[str, threading.Lock] = {}
        self._webhook_locks_guard = threading.Lock()

    def _webhook_lock(self, invoice: str) -> threading.Lock:
        with self._webhook_locks_guard:
            return self._webhook_locks.setdefault(invoice, threading.Lock())

    @staticmethod
    def format_rupiah(value: int) -> str:
        return f"Rp {value:,.0f}".replace(",", ".")

    @staticmethod
    def sale_price(price: int, markup_percent: float) -> int:
        base_price = max(int(price), 0)
        price_with_ppn = base_price * (1 + TelegramStoreService.PPN_PERCENT / 100)
        # A negative markup may reduce the margin, but never below the base cost.
        return max(int(price_with_ppn * (1 + markup_percent / 100)), base_price)

    @staticmethod
    def searchable_text(item: dict[str, object]) -> str:
        parts: list[str] = []
        for key in ("product_name", "category", "brand", "buyer_sku_code"):
            parts.append(str(item.get(key, "")))
        return " ".join(parts).lower()

    @staticmethod
    def normalize_customer_no(customer_no: object) -> str:
        """Strip harmless whitespace so copy-pasted numbers are accepted."""
        normalized = str(customer_no if customer_no is not None else "").strip()
        if not normalized:
            raise ValueError("nomor tujuan wajib diisi.")
        return normalized

    @staticmethod
    def validate_customer_no(product: dict[str, object], customer_no: object) -> str:
        """Validate per category before spending a provider call on an invalid ID."""
        normalized = TelegramStoreService.normalize_customer_no(customer_no)
        # The pre-prod (PPOB) pricelist uses a single "category" key; the
        # postpaid catalog uses product_category + category (sub-category).
        label_source = " ".join(
            str(product.get(key, "") or "")
            for key in ("category", "category_name", "product_category", "brand", "product_name")
        )
        haystack = label_source.lower()
        if len(normalized) > TelegramStoreService.MAX_CUSTOMER_NUMBER_LENGTH:
            if "pulsa" in haystack:
                raise ValueError("Format nomor HP tidak valid. Gunakan 08xxxxxxxxxx.")
            raise ValueError("nomor tujuan terlalu panjang.")

        if "pulsa" in haystack:
            if not TelegramStoreService.MOBILE_NUMBER.fullmatch(normalized):
                raise ValueError("Format nomor HP tidak valid. Gunakan 08xxxxxxxxxx.")
            return normalized

        pln_context = any(
            token in haystack
            for token in ("pln", "token", "listrik", "electricity")
        )
        if pln_context:
            if not TelegramStoreService.ACCOUNT_NUMBER.fullmatch(normalized):
                raise ValueError("Format nomor tujuan PLN tidak valid. Gunakan angka ID meter.")
            return normalized

        if "pdam" in haystack or "air" in haystack:
            if not TelegramStoreService.ACCOUNT_NUMBER.fullmatch(normalized):
                raise ValueError("Format nomor tujuan PDAM tidak valid. Gunakan angka nomor pelanggan.")
            return normalized

        if "bpjs" in haystack:
            if not re.fullmatch(r"\d{10,16}", normalized):
                raise ValueError("Format nomor tujuan BPJS tidak valid. Gunakan angka nomor kartu.")
            return normalized

        if "game" in haystack:
            if not (TelegramStoreService.GAME_ID.fullmatch(normalized) or TelegramStoreService.MOBILE_NUMBER.fullmatch(normalized)):
                raise ValueError("Format nomor tujuan game tidak valid. Gunakan angka User ID.")
            return normalized

        if not (TelegramStoreService.GAME_ID.fullmatch(normalized) or TelegramStoreService.MOBILE_NUMBER.fullmatch(normalized)):
            raise ValueError("Format nomor tujuan tidak valid. Gunakan angka (6-20 digit) atau nomor HP 08xxxxxxxxxx.")
        return normalized

    def _fresh_catalog_products(self) -> list[dict[str, object]]:
        if self.catalog is None:
            return []
        get_fresh = getattr(self.catalog, "get_all_fresh", None)
        if get_fresh is None:
            return []
        return get_fresh()

    def list_products(self, query: str = "", limit: int = 10) -> list[dict[str, object]]:
        cached = self._fresh_catalog_products()
        products = cached
        provider_error: Exception | None = None
        if not products:
            try:
                products = self.digiflazz.price_list()
            except Exception as error:
                provider_error = error
                products = []
            if products and self.catalog is not None:
                self.catalog.replace_all(products)
            elif self.catalog is not None:
                products = self.catalog.get_all()
        if not products and provider_error is not None:
            raise provider_error
        needle = query.lower().strip()
        result: list[dict[str, object]] = []
        for item in products:
            if not item.get("buyer_product_status") or not item.get("seller_product_status"):
                continue
            haystack = self.searchable_text(item)
            if "free fire" in haystack:
                continue
            if str(item.get("buyer_sku_code", "")).lower() in self.BLOCKED_SKUS:
                continue
            brand = str(item.get("brand", "")).strip().lower()
            if brand in self.BLOCKED_MOBILE_BRANDS:
                continue
            searchable = self.searchable_text(item)
            if needle and needle not in searchable:
                continue
            price = int(item.get("price", 0))
            result.append({**item, "sale_price": self.sale_price(price, self.markup_percent)})
            if len(result) >= limit:
                break
        return result

    def _with_sale_price(self, product: dict[str, object]) -> dict[str, object]:
        price = int(product.get("price", 0))
        return {**product, "sale_price": self.sale_price(price, self.markup_percent)}

    def find_product(self, buyer_sku_code: str) -> dict[str, object]:
        provider_error: Exception | None = None
        try:
            matches = self.digiflazz.price_list(buyer_sku_code)
        except Exception as error:
            provider_error = error
            matches = []
        if matches:
            return self._with_sale_price(matches[0])
        if self.catalog is not None:
            for product in self.catalog.get_all():
                if product.get("buyer_sku_code") == buyer_sku_code:
                    return self._with_sale_price(product)
        if provider_error is not None:
            raise provider_error
        raise ValueError(f"Produk tidak ditemukan: {buyer_sku_code}")

    def order(
        self,
        buyer_sku_code: str,
        customer_no: str,
        chat_id: int | None = None,
    ) -> dict[str, object]:
        mode = "sandbox" if self.testing else "prod"
        product = self.find_product(buyer_sku_code)
        customer_no = self.validate_customer_no(product, customer_no)
        same_ref = self._recent_duplicate(buyer_sku_code, customer_no, chat_id, mode)
        if same_ref is not None:
            return same_ref
        balance = int(self.digiflazz.balance())
        if balance <= 0 and not self.testing:
            raise ValueError("Isi saldo dulu melalui menu Tambah Saldo.")
        if not product.get("buyer_product_status") or not product.get("seller_product_status"):
            raise ValueError(f"Produk tidak tersedia: {buyer_sku_code}")
        sale_price = self.sale_price(int(product.get("price", 0)), self.markup_percent)
        if balance < sale_price and not self.testing:
            raise ValueError(
                f"Saldo tidak cukup. Butuh {self.format_rupiah(sale_price)}, "
                f"saldo {self.format_rupiah(balance)}."
            )
        invoice = f"HN-{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"
        response = self.digiflazz.create_transaction(
            buyer_sku_code,
            customer_no,
            invoice,
            testing=self.testing,
        )
        rc = str(response.get("rc", "00"))
        if rc in self.REJECTED_RC:
            # Provider menolak request sebelum transaksi dibuat (mis. rc=45
            # IP belum di-whitelist). Jangan simpan order Pending: user akan
            # mengira transaksi dibuat. rc lain tetap diproses karena
            # provider bisa mengembalikan status Gagal untuk transaksi nyata.
            message = str(
                response.get("message") or f"Digiflazz menolak transaksi (rc {rc})."
            )
            hint = response.get("ip_whitelist_hint")
            if hint:
                message = f"{message}\n\n{hint}"
            raise ApiError(
                message,
                error_code=int(rc) if rc.isdigit() else None,
                payload=response,
            )
        price = int(response.get("price", product.get("price", 0)))
        order = {
            "invoice": invoice,
            "sku": buyer_sku_code,
            "customer_no": customer_no,
            "product": product.get("product_name", buyer_sku_code),
            "price": price,
            "sale_price": self.sale_price(price, self.markup_percent),
            "status": response.get("status", "Pending"),
            "message": response.get("message", ""),
            "mode": mode,
            "created_at": time.time(),
        }
        order["balance_effect"] = 0 if self.testing else -int(order["sale_price"])
        if chat_id is not None:
            order["chat_id"] = int(chat_id)
        self.orders.save(order)
        return order

    def _recent_duplicate(
        self,
        buyer_sku_code: str,
        customer_no: str,
        chat_id: int | None,
        mode: str,
    ) -> dict[str, object] | None:
        """Reuse a pending order only for a quick retry of the same request."""
        cutoff = time.time() - self.ORDER_DEDUPE_SECONDS
        newest: dict[str, object] | None = None
        newest_at = 0.0
        for candidate in self.orders.find_all():
            if candidate.get("sku") != buyer_sku_code:
                continue
            if candidate.get("customer_no") != customer_no:
                continue
            if candidate.get("chat_id") != chat_id:
                continue
            if candidate.get("mode") != mode:
                continue
            if candidate.get("status") in self.FINAL_STATUSES:
                continue
            try:
                created_at = float(candidate.get("created_at"))
            except (TypeError, ValueError):
                continue
            if created_at < cutoff or created_at <= newest_at:
                continue
            newest = candidate
            newest_at = created_at
        return newest

    def apply_status(self, invoice: str, response: dict[str, object]) -> dict[str, object]:
        order = self.orders.find(invoice)
        current_status = str(order.get("status", "Pending"))
        incoming_status = str(response.get("status") or current_status)
        # A success can still be refunded (Gagal), but must never slide back to Pending.
        if current_status == "Sukses" and incoming_status == "Pending":
            return order
        order.update(
            {
                "status": incoming_status,
                "message": response.get("message") or order.get("message", ""),
            }
        )
        self._apply_balance_effect(order, current_status, incoming_status)
        self.orders.save(order)
        self._record_ledger(invoice, str(order.get("sale_price", 0)), str(order["status"]), "status")
        record_audit = getattr(self.orders, "record_audit", None)
        if record_audit is not None:
            record_audit(invoice, "status", str(order["status"]), str(order.get("message", "")))
        return self.orders.find(invoice)

    def _apply_balance_effect(
        self,
        order: dict[str, object],
        previous_status: str,
        incoming_status: str,
    ) -> None:
        """Track how an order changes Digiflazz balance for deposit checks.

        A successful order spends money, while a failure returns it. Only
        the delta between the previous and the new status is recorded so a
        repeated webhook cannot skew the value.
        """
        if order.get("mode") == "sandbox":
            return
        price = abs(int(order.get("sale_price", 0) or 0))
        was_debited = previous_status != self.REFUNDED_STATUS
        is_debited = incoming_status != self.REFUNDED_STATUS
        if was_debited == is_debited:
            return
        delta = price if was_debited else -price
        order["balance_effect"] = int(order.get("balance_effect", 0) or 0) + delta

    def balance_effect_total(self, chat_id: int) -> int:
        """Sum known balance movements of this chat's orders."""
        total = 0
        for order in self.orders.find_all():
            if order.get("chat_id") != chat_id:
                continue
            try:
                total += int(order.get("balance_effect", 0) or 0)
            except (TypeError, ValueError):
                continue
        return total

    def apply_webhook(
        self,
        payload: dict[str, object],
        signature: str | None = None,
        trust_unauthenticated: bool = False,
    ) -> bool:
        if not trust_unauthenticated:
            if not signature:
                return False
            valid = verify_digiflazz_signature(
                self.digiflazz_username,
                self.digiflazz_api_key,
                str(payload.get("ref_id", "")),
                signature,
            )
            if not valid:
                return False
        invoice = str(payload.get("ref_id", ""))
        # Status check, dedupe insert, and status update must be one operation
        # so simultaneous deliveries cannot slip past each other.
        with self._webhook_lock(invoice):
            try:
                current = self.orders.find(invoice)
            except KeyError:
                return False
            if current.get("status") == payload.get("status"):
                return False
            if current.get("status") == "Sukses" and payload.get("status") == "Pending":
                return False
            record_webhook = getattr(self.orders, "record_webhook", None)
            if record_webhook is not None and not record_webhook(payload):
                return False
            self.apply_status(invoice, payload)
            return True

    def verify_signature(self, signature: str, ref_id: str) -> bool:
        return verify_digiflazz_signature(
            self.digiflazz_username,
            self.digiflazz_api_key,
            ref_id,
            signature,
        )

    def verify_signature_key(self) -> str:
        return self.digiflazz_api_key

    def _record_ledger(
        self,
        invoice: str,
        amount: str | int,
        status: str,
        source: str,
    ) -> None:
        normalized = amount or 0
        value = abs(int(normalized))
        record = getattr(self.orders, "record_ledger", None)
        if record is None:
            return
        if status == "Sukses":
            record(invoice, "purchase", -value)
        elif status == "Gagal":
            record(invoice, "reversal", value)

    def status(self, invoice: str) -> dict[str, object]:
        order = self.orders.find(invoice)
        try:
            response = self.digiflazz.transaction_status(
                str(order["sku"]),
                str(order["customer_no"]),
                invoice,
            )
            rc = str(response.get("rc", "00"))
            if rc in self.REJECTED_RC:
                # Cek status ditolak provider (mis. rc=45 IP belum di-whitelist).
                # Respons ini bukan status transaksi, jadi jangan mengubah order
                # lokal dan jangan membalik balance_effect.
                message = str(
                    response.get("message")
                    or f"Digiflazz menolak cek status (rc {rc})."
                )
                hint = response.get("ip_whitelist_hint")
                provider_error = f"{message}\n\n{hint}" if hint else message
                return {**self.orders.find(invoice), "provider_error": provider_error}
            return self.apply_status(invoice, response)
        except Exception:
            pass
        return self.orders.find(invoice)

    def create_deposit(
        self,
        amount: int,
        bank: str,
        owner_name: str,
        chat_id: int | None = None,
        balance_before: int | None = None,
    ) -> dict[str, object]:
        if balance_before is None:
            try:
                balance_before = int(self.digiflazz.balance())
            except Exception:
                balance_before = None
        deposit = dict(self.digiflazz.create_deposit(amount, bank, owner_name))
        if str(deposit.get("rc", "00")) != "00":
            message = str(deposit.get("message", "Digiflazz menolak permintaan deposit."))
            hint = deposit.get("ip_whitelist_hint")
            if hint:
                message = f"{message}\n\n{hint}"
            raise RuntimeError(message)
        deposit.setdefault("status", "Pending")
        if not deposit.get("amount"):
            deposit["amount"] = int(amount)
        if not deposit.get("notes"):
            deposit["notes"] = f"DEP-{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"
        if chat_id is not None:
            deposit["chat_id"] = int(chat_id)
        if balance_before is not None:
            deposit["balance_before"] = int(balance_before)
        deposit.setdefault("created_at", time.time())
        deposit["balance_effect"] = 0
        if hasattr(self.orders, "save_deposit"):
            self.orders.save_deposit(deposit)
        return deposit
