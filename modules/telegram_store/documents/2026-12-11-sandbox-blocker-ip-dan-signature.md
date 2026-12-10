# Sandbox Blocked: Perbaikan IP dan Signature (2026-12-11)

Status: **signature sudah diperbaiki dan terverifikasi live; IP masih diblokir
di sisi akun Digiflazz.**

## 1. Ringkasan Temuan

Ada dua kelas blocker yang sebelumnya tercampur dalam satu pesan
"Sandbox blocked":

| Kelas | Kode | Penyebab | Status |
| --- | --- | --- | --- |
| Signature | `rc=41` "Signature Anda salah" | Bug di kode: endpoint yang salah memakai development key, dan cek status memakai salt yang salah | **Sudah diperbaiki** |
| IP | `rc=45` "IP Anda tidak kami kenali" | IP publik mesin tidak terdaftar di dashboard Digiflazz | **Butuh aksi di dashboard** |

## 2. Bukti Probe Live

Probe langsung ke `api.digiflazz.com` (bukan mock) pada 2026-12-11:

| Endpoint | Key | Salt | Hasil sebelum fix |
| --- | --- | --- | --- |
| `cek-saldo` | development | `depo` | OK (`deposit: 0`) |
| `price-list` | development | `pricelist` | `rc=41` Signature salah |
| `price-list` | production | `pricelist` | OK (71 produk) |
| `deposit` | development | `deposit` | Signature OK, `rc=45` IP ditolak |
| `transaction` status | development | `status` | `rc=45` (tidak pernah sampai validasi salt) |

Kesimpulan probe: **price-list hanya menerima username + production key**,
sedangkan cek-saldo/deposit/transaksi sandbox memakai development key.
Signature deposit/transaksi sudah benar; yang tersisa hanya IP.

## 3. Perbaikan Kode (TDD)

### 3.1 `price_list()` memakai kredensial production

File: `modules/telegram_store/client.py`

Sebelumnya payload memakai `self.username` / `self.api_key`, yang di mode
sandbox berisi development key. Endpoint price-list menolak key tersebut
dengan `rc=41`, sehingga daftar produk gagal dimuat di dashboard sandbox.

Sekarang `price_list()` selalu menandatangani dengan
`production_username` + `production_key` + `"pricelist"`, sementara
cek-saldo, deposit, dan transaksi tetap memakai kredensial sandbox.

Test: `tests/test_pricelist_contract.py`
- `test_price_list_in_sandbox_uses_production_credentials`
- `test_price_list_in_sandbox_ignores_explicit_sandbox_username`

### 3.2 `transaction_status()` memakai salt `ref_id`

File: `modules/telegram_store/client.py`

Sebelumnya mengirim `{"cmd": "status", ..., "sign": md5(user+key+"status")}`.
Kontrak Digiflazz (dan semua implementasi referensi) untuk cek status
prabayar adalah **kirim ulang transaksi yang sama** dengan `ref_id` yang
sama dan `sign = md5(username + api_key + ref_id)`, tanpa field `cmd`.

Test: `tests/test_telegram_store.py`
- `test_digiflazz_client_checks_transaction_status`
- `test_digiflazz_client_status_signature_uses_ref_id_salt`
- `test_digiflazz_client_status_signature_follows_active_key`

### 3.3 Blocker IP jadi actionable

File: `modules/telegram_store/client.py`, `service.py`, `e2e/sandbox_flow.py`

`rc=45` sekarang menghasilkan `ip_whitelist_hint` berisi IP persis dari
pesan provider dan langkah perbaikannya. Hint ini:
- ikut di pesan "Deposit gagal dibuat" di bot (`service.create_deposit`),
- ikut di pesan error cek saldo (`balance()`),
- ikut di detail skenario harness (`_provider_blocker`).

Test: `tests/test_telegram_store.py`,
`tests/test_deposit_provider_error_tdd.py`, `tests/test_balance_contract.py`,
`e2e/tests/test_sandbox_flow.py`.

### 3.4 Dukungan proxy egress

File: `modules/telegram_store/client.py` (`proxy_url`, `build_opener`),
`cli.py`, `e2e/sandbox_flow.py` (`SandboxConfig.proxy_url`)

Jika mesin dev tidak bisa memakai IP yang di-whitelist, arahkan trafik
Digiflazz lewat proxy yang IP-nya sudah terdaftar:

```env
DIGIFLAZZ_PROXY_URL=http://host-proxy:port
```

Tanpa variabel ini, koneksi tetap langsung (tanpa proxy environment).

Test: `tests/test_client_proxy.py`, `tests/test_sandbox_config.py`.

### 3.5 CLI diagnosa

File baru: `modules/telegram_store/diagnose.py`

```powershell
python -m modules.telegram_store.diagnose            # read-only
python -m modules.telegram_store.diagnose --deposit  # ikut buat tiket uji
```

Output memisahkan `egress-ip`, `cek-saldo`, `price-list`, `deposit` dan
menuliskan `next_actions` yang spesifik (IP persis atau kredensial mana
yang salah). Tidak pernah mencetak API key.

Test: `tests/test_diagnose.py`.

## 4. Hasil Verifikasi Live Setelah Perbaikan

```
python -m modules.telegram_store.diagnose --deposit
```

```json
{
  "egress_ip": "43.134.240.76",
  "probes": [
    {"name": "egress-ip",  "status": "ok", "detail": "43.134.240.76"},
    {"name": "cek-saldo",  "status": "ok", "detail": "saldo=0"},
    {"name": "price-list", "status": "ok", "detail": "produk=71"},
    {"name": "deposit",    "status": "blocked",
     "detail": "IP Anda tidak kami kenali: 43.134.240.76 ..."}
  ],
  "next_actions": [
    "Tambahkan IP 43.134.240.76 ke whitelist IP akun Digiflazz ..."
  ]
}
```

Artinya: **tidak ada lagi error signature**. Price-list 71 produk berhasil
dimuat di mode sandbox, cek saldo berhasil. Satu-satunya penolakan tersisa
adalah IP `rc=45`.

## 5. Sisa Blocker: IP (aksi manual di dashboard)

Kode tidak bisa mendaftarkan IP ke akun Digiflazz. Pilih salah satu:

1. **Whitelist IP mesin** ? buka Buyer Area -> Pengaturan Koneksi API,
   tambahkan IP publik mesin (saat ini `43.134.240.76`; bisa berubah bila
   ISP memberi IP dinamis). Ini yang dipakai `deposit` dan `transaction`.
2. **Pakai proxy ber-IP terdaftar** ? set `DIGIFLAZZ_PROXY_URL` ke proxy
   yang IP-nya sudah di-whitelist, lalu jalankan ulang diagnosa.

Catatan: IP publik mesin dev sudah beberapa kali berubah
(`182.11.182.154` -> `140.213.10.207` -> `43.134.240.76`). Untuk pemakaian
jangka panjang, opsi 2 (proxy/VPS tetap) lebih stabil daripada mengejar IP
dinamis.

## 6. Status Test

```
python -m unittest
Ran 1325 tests in 49.227s
OK (skipped=13)
```

Harness real sandbox:

| Skenario | Status | Catatan |
| --- | --- | --- |
| `menu` | `ok` | Tanpa tombol Beli, status menampilkan saldo |
| `topup` | `blocked` | Alur bot benar sampai tiket; provider menolak IP `43.134.240.76` |

Setelah IP di-whitelist (atau proxy diisi), `topup` akan lanjut ke
pembuatan tiket dan konfirmasi saldo tanpa perubahan kode lagi.
