# Rencana E2E Real Sandbox Telegram Store

Tanggal: 2026-12-07

Dokumen ini mencatat rencana pengujian end-to-end untuk bot Telegram
`@hn_assistent_bot` dengan provider Digiflazz sandbox. Tujuannya menguji
alur yang benar-benar dilalui pengguna: klik menu, kirim input, buat tiket,
cek saldo, buat pesanan, lalu cek status akhir.

Aturan kerja:

1. Semua fitur dan perbaikan dikerjakan dengan TDD.
2. Test yang memanggil provider nyata hanya berjalan bila
   `DIGIFLAZZ_REAL_TESTS=1`.
3. Harness tidak mengirim pesan ke chat Telegram pengguna. Pesan keluar
   ditangkap di memori agar pengujian aman dan bisa diulang.
4. Kredensial tidak pernah ditulis ke hasil test, dokumen, atau log.
5. Hasil setiap skenario harus salah satu dari:
   - `ok`: seluruh assertion terpenuhi.
   - `blocked`: alur benar, tetapi provider atau konfigurasi menolak.
   - `failed`: ada perilaku bot yang salah.

## Cakupan Skenario

### A. Menu dan Saldo

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| E2E-01 | Klik `Mulai` | Menu tampil tanpa tombol `Beli` | Real harness |
| E2E-02 | Klik `Cek Status` tanpa transaksi | `Saldo:` tampil, tidak crash | Real harness |
| E2E-03 | Klik `Cek Status` setelah transaksi | Saldo dan invoice terakhir tampil | Real harness |
| E2E-04 | Klik `Mode Transaksi` | Mode awal `Production` | Real harness |
| E2E-05 | Klik `Sandbox` lalu `Mode Transaksi` | Mode berubah ke `Sandbox` | Real harness |
| E2E-06 | Klik `Sandbox` tanpa kredensial sandbox | Pesan gagal jelas, mode tidak berubah | Unit deterministik |
| E2E-07 | Cek saldo provider gagal | `Saldo: tidak tersedia`, bot tetap merespons | Unit deterministik |

### B. Tambah Saldo

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| E2E-08 | Klik `Tambah Saldo` | Saldo, nominal, dan input manual tampil | Real harness |
| E2E-09 | Pilih nominal `Rp 200.000` | Daftar bank sandbox tampil | Real harness |
| E2E-10 | Pilih bank `Flip` | Bot meminta nama pemilik rekening | Real harness |
| E2E-11 | Kirim nama pemilik | Tiket deposit dibuat dan disimpan `Pending` | Real harness |
| E2E-12 | Input nominal manual `300000` | Daftar bank tampil | Real harness |
| E2E-13 | Nominal di bawah minimum | Ditolak, tidak ada tiket | Unit deterministik |
| E2E-14 | Nominal bukan angka | Ditolak, tidak ada tiket | Unit deterministik |
| E2E-15 | Double tap bank | Hanya satu tiket dibuat | Unit deterministik |
| E2E-16 | Cek saldo sebelum dana masuk | `Saldo Belum Masuk`, tiket tetap `Pending` | Real harness |
| E2E-17 | Cek saldo setelah dana masuk | `Saldo Berhasil Ditambahkan`, tiket `Sukses` | Unit deterministik + transfer manual |
| E2E-18 | Cek saldo dua kali | Konfirmasi kedua idempotent | Unit deterministik |
| E2E-19 | Tiket kedaluwarsa | Pesan tiket kedaluwarsa | Unit deterministik |
| E2E-20 | Tiket tanpa saldo awal | Konfirmasi ditolak dengan alasan jelas | Unit deterministik |
| E2E-21 | Provider menolak pembuatan deposit | `Deposit gagal dibuat`, state bersih | Unit deterministik |

Catatan: Digiflazz tidak menyediakan endpoint untuk menambah saldo sandbox
secara otomatis. Konfirmasi `Saldo Berhasil Ditambahkan` hanya bisa terjadi
setelah saldo provider benar-benar bertambah. Karena itu E2E-17 memakai
provider deterministik untuk membuktikan logika konfirmasi, sedangkan
harness real membuktikan tiket benar-benar dibuat.

### C. Pembelian

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| E2E-22 | Klik `Daftar Produk` | Produk tampil dengan harga jual | Real harness |
| E2E-23 | Pilih nomor produk | Detail produk dan permintaan nomor tujuan tampil | Real harness |
| E2E-24 | Kirim nomor tujuan valid | Pesanan dibuat, invoice dan status tampil | Real harness |
| E2E-25 | Klik `Cek Status` setelah pesanan | Status akhir dan saldo tampil | Real harness |
| E2E-26 | Nomor tujuan tidak valid | Pesanan ditolak, produk tetap terpilih | Unit deterministik |
| E2E-27 | Saldo production tidak cukup | Pesan saldo tidak cukup | Unit deterministik |
| E2E-28 | Saldo sandbox nol | Pesanan sandbox tetap boleh dibuat | Real harness |
| E2E-29 | Provider menolak pembuatan pesanan | `Pesanan gagal` dengan alasan provider | Unit deterministik |
| E2E-30 | Provider status gagal | Status lokal `Pending` dipertahankan | Unit deterministik |
| E2E-31 | Double update Telegram | Update kedua diabaikan | Unit deterministik |
| E2E-32 | Invoice milik chat lain | Invoice tidak bisa dibaca | Unit deterministik |

### D. Persistensi dan Pemulihan

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| E2E-33 | Restart setelah pilih bank | Pilihan bank tetap ada | Unit deterministik |
| E2E-34 | Restart setelah tiket dibuat | Tombol cek saldo tetap berfungsi | Unit deterministik |
| E2E-35 | Restart setelah pesanan | Invoice terakhir tetap bisa dicek | Unit deterministik |
| E2E-36 | Webhook final setelah pesanan | Status dan ledger diperbarui sekali | Unit deterministik |
| E2E-37 | Webhook `Pending` datang setelah `Sukses` | Status tidak turun | Unit deterministik |

### E. Keamanan Mode

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| E2E-38 | Mode sandbox | Memakai development key, bukan API key production | Unit deterministik |
| E2E-39 | Mode sandbox tanpa username eksplisit | Ditolak sebelum transaksi | Unit deterministik |
| E2E-40 | Provider menolak IP | Hasil `blocked` dengan pesan `IP Anda tidak kami kenali` | Real preflight |
| E2E-41 | Token/kredensial muncul di hasil | Harness menyensor nilai sensitif | Unit deterministik |

## Blocker yang Diketahui

1. `.env` saat ini tidak memiliki `DIGIFLAZZ_SANDBOX_USERNAME`. Bot live
   akan menolak `/sandbox` sampai nilai itu diisi.
2. Transaksi sandbox dari IP lokal pernah ditolak dengan
   `rc=45 IP Anda tidak kami kenali`. IP publik yang dipakai harus
   didaftarkan di dashboard Digiflazz.
3. `DIGIFLAZZ_TESTING=false` di `.env`, jadi bot live saat ini berjalan di
   production. Harness memaksa client ke sandbox tanpa mengubah `.env`.
4. Konfirmasi saldo akhir membutuhkan dana sandbox yang benar-benar masuk.
   Tanpa transfer manual atau endpoint simulasi dari provider, harness hanya
   boleh melaporkan `blocked` pada langkah tersebut.

## Rencana Pengerjaan

### Task 1 - Dokumen rencana

- [x] Tulis cakupan skenario, blocker, dan aturan hasil.

### Task 2 - Harness E2E real

- [x] Tulis test merah untuk:
  - preflight menolak konfigurasi sandbox yang tidak lengkap;
  - preflight menyensor kredensial;
  - alur menu sampai tiket deposit;
  - alur produk sampai pesanan dan status;
  - provider error menjadi `blocked`, bukan crash.
- [x] Implementasi `modules/telegram_store/e2e/sandbox_flow.py`.
  13 test di `modules/telegram_store/e2e/tests/test_sandbox_flow.py`.
- [x] Jalankan harness dan catat hasil.

### Task 3 - Verifikasi penuh

- [x] `python -m unittest` hijau: 942 test, 13 skip.
- [x] Hasil harness dicatat di dokumen ini.
- [ ] Minta izin commit/push setelah pekerjaan selesai.

## Hasil Harness 2026-12-07

Perintah:

```powershell
$env:DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME='true'
python -m modules.telegram_store.e2e.sandbox_flow `
  --scenario menu --scenario mode --scenario deposit --scenario purchase
```

Override hanya dipakai pada proses harness. Development key tetap dipakai
untuk mode sandbox; API key production tidak dipakai.

| Skenario | Hasil | Bukti |
| --- | --- | --- |
| `menu` | `ok` | Tombol: Mulai, Daftar Produk, Cek Status, Tambah Saldo, Mode Transaksi, Prod, Sandbox. Tidak ada Beli. Status menampilkan `Saldo: Rp 0`. |
| `mode` | `ok` | Sandbox -> Production -> Sandbox berhasil. |
| `deposit` | `blocked` | Menu, nominal, dan bank tampil. Provider menolak pembuatan tiket dengan `IP Anda tidak kami kenali: 182.11.182.154`. |
| `purchase` | `blocked` | Provider menolak price list dengan `Signature Anda salah`. |

Preflight provider juga melaporkan `Signature Anda salah` untuk price list.
Ini berarti development key yang tersedia belum valid untuk endpoint price
list sandbox, atau belum ada kredensial akun sandbox terpisah. Endpoint
`cek-saldo` dengan development key tetap dapat membaca saldo `Rp 0`.

Tidak ada pesan yang dikirim ke chat Telegram pengguna. Pesan ditangkap oleh
harness, dan semua skenario memakai database sementara.

## Langkah agar Blocker Hilang

1. Isi `DIGIFLAZZ_SANDBOX_USERNAME` dengan username akun sandbox dari
   dashboard Digiflazz. Jangan memakai API key production untuk sandbox.
2. Daftarkan IP publik mesin yang menjalankan harness pada whitelist IP
   Digiflazz. Untuk mesin ini IP yang dilaporkan provider adalah
   `182.11.182.154`.
3. Pastikan development key yang dipakai memang key akun sandbox yang
   memiliki akses price list dan transaksi.
4. Setelah ketiga hal itu beres, jalankan ulang harness. Skenario deposit
   akan lanjut sampai tiket `Pending`, dan pembelian akan lanjut sampai
   status provider.
5. Konfirmasi saldo berhasil memerlukan dana sandbox yang benar-benar
   masuk. Sampai provider menyediakan simulasi saldo, langkah ini
   dibuktikan dengan provider deterministik dan test transfer manual.

## Bukti per Skenario

| ID | Bukti otomatis |
| --- | --- |
| E2E-01, E2E-02 | `e2e/tests/test_sandbox_flow.py::test_menu_scenario_has_no_beli_and_shows_balance` dan `tests/test_mode_and_menu_flow_tdd.py::test_menu_has_no_buy_button` |
| E2E-03 | `tests/test_status_menu_tdd.py::test_menu_with_last_transaction_shows_balance` |
| E2E-04, E2E-05 | `e2e/tests/test_sandbox_flow.py::test_mode_scenario_switches_to_sandbox` |
| E2E-06 | `tests/test_mode_and_menu_flow_tdd.py::test_sandbox_failure_is_reported_and_mode_unchanged` |
| E2E-07 | `tests/test_status_menu_tdd.py::test_menu_still_works_when_balance_check_fails` |
| E2E-08 | `tests/test_deposit_flow_tdd.py::test_menu_click_shows_tambah_saldo_menu` |
| E2E-09 | `tests/test_deposit_flow_tdd.py::test_nominal_click_shows_bank_choices` |
| E2E-10 | `tests/test_deposit_flow_tdd.py::test_bank_click_asks_owner_name` |
| E2E-11 | `e2e/tests/test_sandbox_flow.py::test_deposit_flow_reaches_ticket_and_pending_check` |
| E2E-12 | `tests/test_deposit_flow_tdd.py::test_manual_nominal_flow_creates_ticket_and_confirms` |
| E2E-13 | `tests/test_deposit_flow_tdd.py::test_manual_nominal_below_minimum_is_rejected` |
| E2E-14 | `tests/test_deposit_flow_tdd.py::test_invalid_manual_nominal_is_rejected` |
| E2E-15 | `tests/test_chat_queue_and_idempotency_tdd.py::test_double_tap_bank_button_creates_one_ticket` |
| E2E-16 | `e2e/tests/test_sandbox_flow.py::test_deposit_flow_reaches_ticket_and_pending_check` |
| E2E-17 | `tests/test_deposit_flow_tdd.py::test_confirmation_after_balance_credit_reports_success` |
| E2E-18 | `tests/test_deposit_flow_tdd.py::test_confirmation_is_idempotent` |
| E2E-19 | `tests/test_deposit_balance_mutations_tdd.py::test_expired_deposit_ticket_is_reported` |
| E2E-20 | `tests/test_deposit_flow_tdd.py::test_confirmation_without_baseline_reports_unknown` |
| E2E-21 | `tests/test_deposit_provider_error_tdd.py` |
| E2E-22, E2E-23 | `e2e/tests/test_sandbox_flow.py::test_purchase_flow_reaches_status` |
| E2E-24, E2E-25 | `tests/test_purchase_flow_tdd.py::test_menu_to_successful_purchase` dan `test_status_after_purchase_reports_provider_status` |
| E2E-26 | `tests/test_purchase_flow_tdd.py::test_purchase_with_invalid_customer_number_keeps_product_selected` |
| E2E-27 | `tests/test_purchase_flow_tdd.py::test_purchase_with_insufficient_balance_is_reported` |
| E2E-28 | `tests/test_sandbox_deposit.py` dan harness nyata dengan saldo `Rp 0` |
| E2E-29 | `tests/test_purchase_flow_tdd.py::test_purchase_when_provider_rejects_creation_is_reported` |
| E2E-30 | `tests/test_purchase_flow_tdd.py::test_status_when_provider_status_fails_keeps_local_order` |
| E2E-31 | `tests/test_purchase_flow_tdd.py::test_duplicate_update_is_processed_once` |
| E2E-32 | `tests/test_purchase_flow_tdd.py::test_status_from_other_chat_cannot_read_invoice` |
| E2E-33, E2E-34 | `tests/test_restart_steps_tdd.py::test_deposit_bank_choice_survives_restart` dan `test_deposit_confirmation_button_survives_restart` |
| E2E-35 | `tests/test_purchase_flow_tdd.py::test_status_survives_bot_restart` |
| E2E-36 | `tests/test_purchase_flow_tdd.py::test_webhook_updates_order_created_from_menu` |
| E2E-37 | `tests/test_order_status_guard_tdd.py::test_late_pending_webhook_does_not_downgrade_success` |
| E2E-38, E2E-39 | `tests/test_sandbox_config.py` |
| E2E-40 | `e2e/tests/test_sandbox_flow.py::test_deposit_provider_ip_rejection_is_blocked` dan hasil harness nyata |
| E2E-41 | `e2e/tests/test_sandbox_flow.py::test_report_redacts_credentials_echoed_into_chat` |

