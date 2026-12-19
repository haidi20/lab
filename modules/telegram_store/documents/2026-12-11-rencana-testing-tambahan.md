# Rencana Testing Tambahan - Telegram Store (Digiflazz Sandbox)

Tanggal: 2026-12-11
Modul: `modules/telegram_store`
Status: dikerjakan dengan TDD

Dokumen ini menjawab "testing apa lagi yang perlu dibuat?" berdasarkan probe
kode nyata, bukan asumsi. Fokusnya bukan menambah jumlah test, tetapi menutup
celah yang bisa merugikan uang atau membuat user menunggu transaksi yang
sebenarnya tidak pernah dibuat provider.

## Temuan Probe (sebelum perbaikan)

| # | Probe | Hasil nyata | Dampak |
| --- | --- | --- | --- |
| 1 | `service.order()` saat `create_transaction` mengembalikan `rc=45` | Order tetap tersimpan dengan status `Pending`, bot menampilkan "Pesanan Dibuat" | User mengira transaksi dibuat padahal ditolak provider |
| 2 | `service.status()` saat provider mengembalikan `rc=45` + `status=Gagal` | Order lokal `Pending` berubah menjadi `Gagal`, `balance_effect` dibalik (refund palsu) | Konfirmasi deposit berikutnya bisa salah karena saldo dianggap kembali |
| 3 | `DigiflazzClient.price_list()` dengan `DIGIFLAZZ_API_KEY` kosong | Request tetap dikirim, provider membalas `rc=41 Signature Anda salah` | Pesan error menyesatkan, operator mencari masalah signature padahal konfigurasi kosong |
| 4 | `diagnose` saat koneksi/proxy gagal | `next_actions` hanya "cek-saldo gagal: ..." | Tidak mengarahkan operator memeriksa `DIGIFLAZZ_PROXY_URL` |
| 5 | `transaction_status` `rc=45` di level client | Belum ada test hint IP khusus jalur status | Regresi hint tidak terdeteksi |
| 6 | Diagnosa terhadap provider nyata | Belum ada test opt-in yang menjalankan `diagnose()` langsung | Perubahan klasifikasi `ok/blocked/failed` tidak teruji end-to-end |
| 7 | Proxy dikonfigurasi tetapi mati | Belum ada test jalur HTTP nyata lewat proxy gagal | Proxy bisa diam-diam tidak dipakai |
| 8 | Harness top-up saat provider error koneksi (`ApiError`) | Belum ada test khusus; hanya `OSError` | Skenario proxy mati bisa salah klasifikasi |

## Task TDD

### Task 1 - Kontrak `rc` provider pada pembuatan & cek transaksi (P0, uang)

File test: `tests/test_provider_rc_contract_tdd.py`

- `test_create_transaction_rejection_does_not_save_pending_order`
- `test_create_transaction_rejection_surfaces_ip_whitelist_hint`
- `test_status_rejection_keeps_local_order_pending`
- `test_status_rejection_does_not_reverse_balance_effect`
- `test_status_rejection_surfaces_provider_error_to_chat`

Implementasi:
- `TelegramStoreService.order()`: bila respons punya `rc` dan bukan `00`/`0`,
  raise `ApiError` berisi pesan + `ip_whitelist_hint`; jangan simpan order.
- `TelegramStoreService.status()`: bila respons `rc` bukan `00`/`0`,
  kembalikan order lokal apa adanya + field `provider_error` (hint), jangan
  panggil `apply_status`.
- `TelegramStoreBot`: tampilkan `provider_error` pada layar Status Transaksi.

### Task 2 - Validasi konfigurasi price-list (P1)

File test: `tests/test_provider_rc_contract_tdd.py`

- `test_price_list_without_production_key_fails_fast`
- `test_price_list_without_production_username_fails_fast`

Implementasi:
- `DigiflazzClient.price_list()`: raise `RuntimeError` jelas sebelum request
  bila username/key production kosong. Jangan panggil transport.

### Task 3 - Diagnosa: aksi untuk kegagalan koneksi/proxy (P1)

File test: `tests/test_diagnose.py`

- `test_connection_failure_points_to_proxy_setting`

Implementasi:
- `_actions_for`: kegagalan non-IP/non-signature menambahkan langkah cek
  koneksi dan `DIGIFLAZZ_PROXY_URL`.

### Task 4 - Hint IP pada `transaction_status` (P2)

File test: `tests/test_telegram_store.py`

- `test_digiflazz_client_transaction_status_reports_unregistered_ip`

Implementasi: sudah ada di client; test ini mengunci kontraknya.

### Task 5 - Proxy benar-benar dipakai lewat HTTP nyata (P2)

File test: `tests/test_client_proxy.py`

- `test_dead_proxy_fails_with_connection_error_not_direct_call`

Implementasi: tidak perlu perubahan bila jalur proxy sudah benar; test
membuktikan request tidak jatuh ke koneksi langsung.

### Task 6 - Harness top-up: error koneksi = blocked, bukan crash (P2)

File test: `e2e/tests/test_sandbox_flow.py`

- `test_topup_scenario_reports_blocked_when_provider_connection_fails`

### Task 7 - Diagnosa provider nyata (opt-in, P2)

File test: `tests/test_diagnose_real.py` (skip kecuali `DIGIFLAZZ_REAL_TESTS=1`)

- `test_real_diagnose_returns_classified_probes`
- `test_real_diagnose_blocked_probes_have_next_actions`

Tidak mengirim pesan Telegram dan tidak mencetak kredensial.

## Definisi Selesai

- Semua test merah terbukti gagal karena alasan yang benar.
- Implementasi minimal membuat semua hijau.
- `python -m unittest` hijau.
- Bot di-restart dan fingerprint kode sama dengan disk (dilakukan setelah
  izin commit/push, mengikuti AGENTS.md).

## Hasil Eksekusi (2026-12-11)

| Task | Test | Status |
| --- | --- | --- |
| 1. Kontrak rc provider di order/status | `tests/test_provider_rc_contract_tdd.py` (11 test) | hijau |
| 2. Validasi konfigurasi price-list | `test_provider_rc_contract_tdd.py` (3 test) | hijau |
| 3. Diagnosa: aksi untuk kegagalan koneksi | `tests/test_diagnose_actions_tdd.py` (1 test) | hijau |
| 4. Hint IP pada `transaction_status` | `tests/test_telegram_store.py` (1 test baru) | hijau |
| 5. Proxy mati gagal koneksi, bukan direct | `tests/test_proxy_dead_tdd.py` (1 test) | hijau |
| 6. Harness top-up: error koneksi = blocked | `e2e/tests/test_topup_connection_failure_tdd.py` (1 test) | hijau |
| 7. Diagnosa provider nyata (opt-in) | `tests/test_diagnose_real.py` (2 test) | skip tanpa `DIGIFLAZZ_REAL_TESTS=1` |

Perilaku baru sebelum/sesudah:

| Kasus | Sebelum | Sesudah |
| --- | --- | --- |
| Provider tolak transaksi `rc=45` | Order `Pending` tersimpan, bot bilang "Pesanan Dibuat" | `Pesanan gagal: ... whitelist ...`, tidak ada order tersimpan |
| Cek status `rc=45` | Order `Pending` jadi `Gagal`, `balance_effect` dibalik | Order tetap `Pending`, saldo tidak diubah, layar menampilkan error provider |
| Price-list tanpa production key | Request dikirim, provider menjawab `rc=41` | Gagal cepat: `set DIGIFLAZZ_API_KEY` / `DIGIFLAZZ_USERNAME` |
| Diagnosa saat koneksi/proxy gagal | "cek-saldo gagal: ..." | Ditambah arahan cek koneksi dan `DIGIFLAZZ_PROXY_URL` |
| Status transaksi `Gagal` dengan rc lain | Diproses normal | Tetap diproses normal (tidak berubah) |

Catatan: `rc=41` (signature) dan `rc=45` (IP) dianggap penolakan request,
bukan status transaksi. Status `Gagal` dari provider tetap berlaku.

Gate akhir: `python -m unittest` → 1341 test, OK, 14 skipped.

## Temuan Tambahan (setelah gate)
- `diagnose` mengklasifikasikan rate-limit price list sebagai `failed` dan
  menyarankan cek koneksi/`DIGIFLAZZ_PROXY_URL`. Ini menyesatkan karena
  provider hanya membatasi frekuensi. Sekarang `blocked` dengan aksi
  "tunggu 1-5 menit" tanpa mengubah proxy/kredensial.
- Test pengunci: `tests/test_diagnose.py::test_price_list_rate_limit_is_blocked_and_asks_to_wait`.
- Gate ulang: `python -m unittest` → 1342 test, OK, 14 skipped.
