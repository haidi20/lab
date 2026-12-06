# Rencana Testing Flow Lanjutan Telegram Store

Tanggal: 2026-12-05

Dokumen ini mencatat hasil audit alur bot, keputusan aturan bisnis, dan
urutan pengerjaan test lanjutan. Setiap task dikerjakan dengan TDD:

1. Tulis test yang gagal.
2. Jalankan test dan pastikan gagal karena alasan yang benar.
3. Implementasi perubahan terkecil.
4. Jalankan test sampai hijau.
5. `$gitpush` agar progres tercatat di Git.

## Ringkasan Audit

Alur yang sudah kuat:

- Deposit 47 test, beli 27 test, status 11 test, mode dan menu 14 test.
- Webhook signature, ledger, polling resilience, supervisor, dan sandbox
  real (skip secara default).

Celah yang sudah dibuktikan lewat probe:

| Prioritas | Masalah | Dampak |
| --- | --- | --- |
| P0 | Invoice sandbox dipakai ulang di production | Transaksi nyata tidak dibuat |
| P0 | Pembelian ulang nomor yang sama diblokir selamanya | Pembelian sah berikutnya tidak diproses |
| P0 | Invoice berstatus Gagal tidak bisa diulang | Pelanggan tidak bisa retry |
| P0 | Webhook Pending yang telat menurunkan status Sukses | Status transaksi salah |
| P1 | Double tap tombol bank membuat dua tiket deposit | Dua Virtual Account aktif |
| P1 | Update di chat yang sama dibuang saat bot sibuk | Pesan pengguna hilang tanpa balasan |
| P1 | Refund transaksi gagal bisa dianggap deposit masuk | Saldo palsu terkonfirmasi |
| P2 | Cek duplikat dilakukan setelah cek saldo | Pesan "saldo tidak cukup" menyesatkan |

## Aturan Bisnis yang Dipakai

1. Dedupe order hanya untuk retry dalam jendela waktu singkat (120 detik),
   pada chat, SKU, nomor tujuan, dan mode yang sama.
2. Order dengan status terminal (`Sukses` atau `Gagal`) tidak dipakai ulang.
3. Status `Sukses` tidak boleh turun menjadi `Pending` karena webhook telat.
4. Semua update pada chat yang sama diantrekan, tidak dibuang.
5. Tiket deposit yang identik dalam jendela 120 detik ditampilkan ulang,
   bukan dibuat baru.
6. Konfirmasi deposit memperhitungkan mutasi saldo lain yang diketahui
   (pembelian dan refund) sejak tiket dibuat.
7. Tiket deposit kedaluwarsa setelah 24 jam.
8. Pesan Telegram dipecah otomatis jika melebihi 4096 karakter.

## Task

### Task 0 - Dokumen rencana

- [x] Tulis rencana, aturan bisnis, dan daftar task di dokumen ini.

### Task 1 - Dedupe order per mode dan jendela waktu

- [x] Selesai. Test: `modules/telegram_store/tests/test_order_dedupe_tdd.py`
  (8 test). Implementasi: `TelegramStoreService.ORDER_DEDUPE_SECONDS`,
  `FINAL_STATUSES`, `_recent_duplicate()`.

Test merah:

- `test_sandbox_order_is_not_reused_in_production`
- `test_production_order_is_not_reused_in_sandbox`
- `test_repeat_purchase_after_success_creates_new_invoice`
- `test_failed_order_can_be_retried_with_new_invoice`
- `test_duplicate_order_returns_existing_invoice_even_when_balance_is_low`
- `test_duplicate_order_after_dedupe_window_creates_new_invoice`

Implementasi:

- Simpan `mode` dan `created_at` pada order.
- Cari kandidat duplikat sebelum cek saldo.
- Hanya pakai ulang order `Pending` di mode sama dalam 120 detik.

### Task 2 - Status transaksi tidak turun

- [x] Selesai. Test: `modules/telegram_store/tests/test_order_status_guard_tdd.py`
  (6 test). Implementasi: penjaga `Sukses -> Pending` di `apply_status` dan
  `apply_webhook`; refund `Sukses -> Gagal` tetap diizinkan.

Test merah:

- `test_late_pending_webhook_does_not_downgrade_success`
- `test_late_pending_status_check_does_not_downgrade_success`
- `test_failed_order_can_still_become_success`

Implementasi:

- Tolak perubahan `Sukses` menjadi `Pending` pada `apply_status`.
- Tetap izinkan `Gagal` menjadi `Sukses` bila provider mengoreksi hasil.

### Task 3 - Antrean update dan idempotensi aksi

- [x] Selesai. Test: `modules/telegram_store/tests/test_chat_queue_and_idempotency_tdd.py`
  (4 test). Implementasi: lock per chat menunggu giliran,
  `_create_deposit_once()` memakai cache 120 detik per alur deposit.

Test merah:

- `test_concurrent_updates_in_same_chat_are_not_dropped`
- `test_double_tap_bank_button_creates_one_ticket`
- `test_double_tap_confirmation_answers_once`

Implementasi:

- Lock per chat menunggu giliran, bukan langsung membuang update.
- Tiket deposit identik dalam 120 detik ditampilkan ulang.
- Konfirmasi kedua menampilkan status sudah dikonfirmasi.

### Task 4 - Konfirmasi deposit tahan refund

- [x] Selesai. Test: `modules/telegram_store/tests/test_deposit_balance_mutations_tdd.py`
  (4 test). Implementasi: `balance_effect` per order,
  `TelegramStoreService.balance_effect_total()`, `DEPOSIT_TTL_SECONDS` 24 jam,
  dan `created_at` pada tiket deposit.

Test merah:

- `test_refund_after_failed_purchase_does_not_confirm_deposit`
- `test_purchase_after_deposit_still_confirms_deposit`
- `test_expired_deposit_ticket_is_reported`

Implementasi:

- Catat mutasi saldo per chat saat order dibuat dan saat refund.
- Bandingkan saldo dengan baseline ditambah nominal deposit dan mutasi lain.
- Tandai tiket lebih tua dari 24 jam sebagai kedaluwarsa.

### Task 5 - Batas Telegram dan grup

- [x] Selesai. Test:
  `modules/telegram_store/tests/test_telegram_limits_and_group_tdd.py`
  (4 test). Implementasi: `split_message()`, pemecahan di `_send_message()`,
  dan lock per invoice pada `apply_webhook()`.

Test merah:

- `test_long_message_is_split_below_telegram_limit`
- `test_group_chat_state_and_invoice_are_isolated`
- `test_simultaneous_duplicate_webhooks_apply_once`

Implementasi:

- Pecah pesan panjang per baris tanpa melewati 4096 karakter.
- Pastikan state dan invoice memakai `chat_id` grup.
- Pastikan dedupe webhook aman saat dua request bersamaan.

### Task 6 - Restart di setiap langkah

- [x] Selesai. Test: `modules/telegram_store/tests/test_restart_steps_tdd.py`
  (3 test) bersama test persistensi yang sudah ada di
  `test_session_state.py` dan `test_deposit_flow_tdd.py`.

Test merah:

- `test_deposit_bank_choice_survives_restart`
- `test_deposit_confirmation_button_survives_restart`
- `test_purchase_customer_step_survives_restart`

Implementasi:

- Lengkapi persistensi state yang belum tercakup.

### Task 7 - Kontrak signature cek saldo Digiflazz

- [x] Selesai. Test: `modules/telegram_store/tests/test_balance_contract.py`
  (6 test). Implementasi: `DigiflazzClient.balance()` memakai salt signature
  `"depo"`, sesuai dokumentasi cek saldo Digiflazz.

Bukti probe live (read-only, tanpa mengirim pesan ke chat):

- `price-list` production sukses, jadi username dan API key valid.
- `cek-saldo` production ditolak `rc=41` `Signature Anda salah` saat salt
  `deposit` dipakai. Salt `Depo`, `DEPO`, dan `cmd=depo` juga ditolak.
- Dengan salt `depo` dan development key, `cek-saldo` mengembalikan
  `{"data": {"deposit": 0}}` tanpa `rc`, artinya signature diterima.
- Setelah salt diperbaiki, `cek-saldo` dengan API key production tetap
  ditolak `rc=41` untuk salt `depo`, `deposit`, `pricelist`, `cek-saldo`,
  dan salt kosong, sementara `price-list` dengan key yang sama berhasil.
  Jadi sisa kegagalan ada di sisi akun/kredensial production (akses fitur
  deposit atau whitelist IP), bukan di rumus signature.

Test merah:

- `test_balance_signature_uses_depo_salt`
- `test_balance_signature_uses_development_key_in_sandbox`
- `test_balance_returns_to_production_key_after_mode_switch`

Verifikasi live menu Telegram lewat Bot API:

- `getMyCommands` tidak memuat `beli`.
- `MENU_KEYBOARD` hanya berisi `Mulai`, `Daftar Produk`, `Cek Status`,
  `Tambah Saldo`, `Mode Transaksi`, `Prod`, dan `Sandbox`.
- `/status` dan `/cekstatus` membentuk baris `Saldo: <code>Rp ...</code>`,
  atau `Saldo: <b>tidak tersedia</b>` bila cek saldo gagal.

### Task 8 - Fingerprint mencakup seluruh source package

- [x] Selesai. Test: `test_code_staleness.py` dan `test_runtime_guard.py`
  (5 test baru). Implementasi: `runtime.code_fingerprint()` menghitung hash
  semua `*.py` di `modules/telegram_store/`, bukan hanya `bot.py`.

Alasan: setelah `client.py` diperbaiki, `/health` tetap bisa menampilkan
`Kode: Terbaru` karena fingerprint lama hanya membaca `bot.py`. Akibatnya
bot yang masih memakai kode lama dianggap sudah terbaru.

Test merah:

- `test_fingerprint_of_directory_covers_every_source_file`
- `test_change_in_non_bot_module_is_detected_as_stale`
- `test_default_fingerprint_covers_every_package_source`
- `test_fingerprint_tracks_package_source_content`

Implementasi:

- Tambah `BOT_PACKAGE_PATH`.
- `code_fingerprint()` mendukung file dan direktori.
- Hash direktori menggabungkan nama file dan isi setiap `*.py` secara
  berurutan, sehingga perubahan di `client.py`, `service.py`, atau modul
  lain ikut terdeteksi.

### Task 9 - Bersihkan pinned message lama "Format: /beli"

- [x] Selesai. Test: `test_legacy_beli_pinned_cleanup.py` (9 test).
  Implementasi: `TelegramStoreBot.cleanup_legacy_beli_pin()` memanggil
  `getChat`, menghapus pesan pinned yang cocok, lalu `unpinChatMessage`.

Alasan: menu "Beli" sudah dihapus dari kode, tetapi pesan pinned lama
`Format: /beli` masih tampil di chat dan terbaca sebagai menu. Bot API tidak
bisa menghapus riwayat tanpa `chat_id`, jadi cleanup dijalankan saat update
pertama masuk di chat tersebut.

Test merah:

- `test_old_beli_pinned_message_is_deleted_and_unpinned`
- `test_current_menu_pinned_message_is_left_alone`
- `test_chat_without_pinned_message_is_left_alone`
- `test_cleanup_runs_once_per_chat`
- `test_cleanup_is_skipped_when_disabled`
- `test_cleanup_failure_does_not_break_the_reply`
- `test_delete_failure_still_unpins`
- `test_old_beli_pin_behind_other_text_is_still_cleaned`
- `test_build_bot_from_env_enables_legacy_pin_cleanup`

Implementasi:

- `build_bot_from_env()` mengirim `cleanup_legacy_pinned=True`.
- Pola pencarian `format:\s*/beli\b` memakai `search`, sehingga teks
  pembuka sebelum baris `Format: /beli` tetap terdeteksi.
- `getChat` gagal tidak menandai chat selesai, jadi cleanup dicoba lagi
  pada update berikutnya.
- `deleteMessage` gagal tetap dilanjutkan `unpinChatMessage` agar pesan
  lama tidak lagi menempel di atas chat.

## Kriteria Selesai

- Semua test baru hijau.
- `python -m unittest` hijau.
- Bot direstart dan fingerprint log sama dengan fingerprint disk.
- Setiap task masuk commit dan push terpisah.
