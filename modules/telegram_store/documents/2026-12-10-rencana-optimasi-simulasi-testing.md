# Rencana Optimasi Simulasi Testing Telegram Store

Tanggal: 2026-12-10
Modul: `modules/telegram_store`
Status: rencana (belum dieksekusi)

Dokumen ini menjawab dua pertanyaan:

1. Simulasi testing apa yang masih perlu dioptimalkan?
2. Skenario apa yang belum dikerjakan sama sekali?

Semua temuan di bawah berasal dari probe kode nyata (handler bot + store
sementara), bukan asumsi. Setiap task tetap wajib TDD: test merah dulu,
implementasi, lalu hijau.

## 1. Baseline Saat Ini

| Metrik | Nilai |
| --- | --- |
| `python -m unittest` | 1290 test, 13 skip, OK (~68-83 detik) |
| `python -m pytest modules/telegram_store` | 541 passed, 23 skipped, 27 subtests, ~49 detik |
| Test file di `tests/` | 52 file |
| Skenario harness E2E | `menu`, `mode`, `deposit`, `topup`, `purchase` |
| Simulator transkrip | `python -m modules.telegram_store.e2e.simulate_topup` |
| Harness real sandbox | `blocked` di pembuatan tiket (IP belum terdaftar, price list signature ditolak) |
| Coverage | belum diukur (`coverage` belum terpasang, tidak ada CI) |

## 2. Hasil `$find-skills`

Pencarian: `telegram bot testing`, `e2e testing`, `test driven development`,
`test strategy`, `regression testing`, `playwright`, `telegram bot`.

| Skill | Install | Sumber | Keputusan |
| --- | --- | --- | --- |
| `obra/superpowers@test-driven-development` | 309.2K | obra | Tidak install. Aturan TDD sudah wajib di `AGENTS.md`. |
| `microsoft/playwright-cli` | 240.9K | Microsoft | Tidak relevan. Target bot adalah chat Telegram, bukan browser. |
| `wshobson/agents@e2e-testing-patterns` | 26.1K | wshobson | Tidak install. Pola E2E generik, tidak menyentuh Bot API. |
| `affaan-m/ecc@ai-regression-testing` | 13.1K | komunitas | Tidak install. Fokus regresi AI, bukan alur transaksi. |
| `anthropics/knowledge-work-plugins@testing-strategy` | 7.2K | Anthropic | Tidak install. Strategi umum; kebutuhan kita spesifik Bot API + Digiflazz. |
| `petrkindlmann/qa-skills@test-strategy` | 2.5K | komunitas | Tidak install. |
| `nzhulikov/telegram-bot-skills@...local-bot-api` | 40 | komunitas | Tidak install. Install terlalu rendah. |
| `xditya/tgbot-test-skill` | 11 | komunitas | Tidak install. |

Skill lokal yang dipakai (sudah ada, lebih spesifik):

- `.agents/skills/telegram-bot-ux` — kontrak layar, recovery, microcopy.
- `.agents/skills/telegram-bot-keyboards-ui` — `callback_data` 1-64 byte,
  validator `scripts/validate_keyboard.py`.

Kesimpulan: tidak ada skill baru yang layak dipasang. Celah yang ditemukan
adalah celah produk/test internal, bukan celah pengetahuan skill.

## 3. Metode Audit

Probe dijalankan dengan `TelegramStoreBot` asli, provider deterministik, dan
SQLite sementara. Tidak ada pesan yang dikirim ke Telegram dan tidak ada
screenshot. Yang dicatat: teks pesan, `reply_markup`, dan status store.

Probe yang dijalankan:

1. Alur top-up sukses lalu cek ulang tiket yang sudah `Sukses`.
2. Tiket kedaluwarsa (`created_at` dimundurkan melewati TTL).
3. Cek saldo saat provider error.
4. `/produk` lalu `Sembunyikan` lalu tombol `/angka`.
5. Katalog 25 produk pada `/start`.
6. Nominal manual invalid, nominal di bawah minimum, bank BCA di mode sandbox,
   nama pemilik kosong.
7. `/start` saat cek saldo error dan `/produk` saat price list error.
8. Klik nomor produk di luar katalog.
9. Command lama yang masih merespons: `/perintah`, `/cekstatus`, `/mode`,
   `/health`.
10. Alur beli sampai `Pesanan Dibuat`.

## 4. Temuan

### P0 - Layar buntu tanpa tombol lanjut

Skill `telegram-bot-ux` mewajibkan setiap state punya aksi lanjut atau jalan
keluar. Hasil probe: lima layar penting mengirim `reply_markup = None`.

| Layar | Lokasi | Bukti probe | Dampak |
| --- | --- | --- | --- |
| `Deposit Sudah Dikonfirmasi` | `bot.py:1274` | markup `None` | User tidak bisa lanjut ke produk/top-up tanpa mengetik |
| `Tiket deposit kedaluwarsa` | `bot.py:1283` | markup `None` | Tidak ada tombol buat tiket baru |
| `Saldo awal tiket tidak tersedia` | `bot.py:1291` | markup `None` | Buntu |
| `Nominal tiket tidak tersedia` | `bot.py:1303` | markup `None` | Buntu |
| `Cek saldo gagal: ...` | `bot.py:1298` | markup `None` | Tidak ada tombol coba lagi |
| `Daftar produk gagal dimuat` | `bot.py:1118` | markup `None` | Tidak ada retry |
| `Pesanan Dibuat` | `bot.py:1175` | markup `None` | Hanya teks `/status`, tanpa tombol |
| `Nominal deposit tidak valid` / di bawah minimum | `bot.py:1082` | markup `None` | Tidak ada tombol pilih nominal lagi |
| `Bank tidak didukung` | `bot.py:1426` | markup `None` | Tidak ada tombol kembali ke daftar bank |

Catatan: layar sukses, pending, dan tiket sudah diperbaiki pada commit
`dc3be08`. Lima layar lain di atas masih buntu.

### P0 - Menu lama masih hidup di jalur ketik

Registry command sudah minimal (`start`, `produk`, `tambahsaldo`), tetapi
handler masih merespons command lama saat diketik manual:

| Input | Respons nyata | Status |
| --- | --- | --- |
| `/perintah` | dashboard `/start` | masih aktif |
| `/cekstatus` | teks saldo + transaksi terakhir | masih aktif |
| `/mode` | info mode + instruksi `/prod` / `/sandbox` | masih aktif |
| `/health` | status polling, Digiflazz, saldo, kode | masih aktif |
| `/angka` | reply keyboard angka muncul lagi | masih aktif |
| `/sembunyikan` | mengirim tombol `Tampilkan angka` (`/angka`) | masih aktif |

`/produk` juga masih memakai **reply keyboard** (`product_keypad`, `bot.py:159`)
berisi angka + `Sembunyikan`, bukan inline keyboard seperti `/start`. Artinya
menu "angka" yang diminta dihapus masih bisa muncul dari dua jalur.

### P1 - Beli tanpa langkah konfirmasi

Probe: pilih produk -> kirim nomor tujuan -> `<b>Pesanan Dibuat</b>` langsung
terbentuk. Tidak ada layar review yang menampilkan produk, harga, dan nomor
tujuan sebelum transaksi dikirim ke provider. Skill UX menyarankan konfirmasi
untuk aksi yang berdampak biaya.

### P1 - Status tidak proaktif

`webhook_server.py` hanya memanggil `service.apply_webhook()` lalu membalas
JSON. Bot tidak mengirim pesan ke chat saat status berubah. User harus menekan
`/status` manual. Untuk transaksi yang selesai/gagal, ini membuat user menunggu
tanpa kepastian.

### P1 - Katalog hanya 10 produk tanpa navigasi

Probe dengan 25 produk: `/start` hanya merender tombol `1..10`, tanpa tombol
halaman berikutnya atau pencarian. `service.list_products(limit=10)`
(`service.py:172`). Produk ke-11 dan seterusnya tidak bisa dipilih dari UI.

### P1 - Setiap `/start` memanggil provider tanpa throttle

`send_start_dashboard` (`bot.py:766`) memanggil `digiflazz.balance()` pada
setiap `/start`. Tidak ada cache atau throttle per chat. Spam `/start` berarti
spam cek saldo ke provider dan berpotensi kena rate limit.

### P2 - Infrastruktur test

- Tidak ada pengukuran coverage.
- Tidak ada CI (`.github/workflows` tidak ada).
- Beberapa test lambat karena `sleep` nyata (hingga 4 detik per test).
- `test_skill_keyboard_contract_tdd.py` hanya memvalidasi alur top-up, belum
  alur beli/status.

## 5. Matriks Skenario Simulasi yang Belum Ada

Kolom "Jenis" mengikuti pola yang sudah dipakai repo:
`unit` = deterministik di `tests/`, `e2e` = harness `e2e/sandbox_flow.py`,
`transcript` = `e2e/simulate_topup.py`.

### A. Recovery layar buntu

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| R-01 | Cek tiket yang sudah `Sukses` | `Deposit Sudah Dikonfirmasi` + `[Tambah Saldo Lagi] [Menu Utama]` | unit |
| R-02 | Cek tiket kedaluwarsa | `Tiket deposit kedaluwarsa` + `[Buat Tiket Baru] [Menu Utama]` | unit |
| R-03 | Tiket tanpa `balance_before` | Pesan jelas + `[Tambah Saldo] [Menu Utama]` | unit |
| R-04 | Tiket tanpa nominal | Pesan jelas + `[Tambah Saldo] [Menu Utama]` | unit |
| R-05 | Cek saldo gagal | `Cek saldo gagal` + `[Coba Lagi] [Menu Utama]` | unit |
| R-06 | `/produk` gagal | `Daftar produk gagal dimuat` + `[Coba Lagi] [Menu Utama]` | unit |
| R-07 | Nominal invalid / < minimum | Keyboard nominal dikirim ulang | unit |
| R-08 | Bank tidak didukung | Keyboard bank dikirim ulang | unit |
| R-09 | Nama pemilik kosong | Prompt diulang + tombol bank | unit |

### B. Keamanan alur beli

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| B-01 | Kirim nomor tujuan | Layar review: produk, harga, nomor, `[Buat Pesanan] [Batal]` | unit |
| B-02 | Tekan `Batal` | Kembali ke pilihan produk, tidak ada order | unit |
| B-03 | Tekan `Buat Pesanan` | Order dibuat, `[Cek Status] [Menu Utama]` | unit |
| B-04 | Double tap `Buat Pesanan` | Satu order saja | unit |
| B-05 | Layar status | `[Cek Ulang] [Menu Utama]` | unit |
| B-06 | Review kedaluwarsa (>30 menit) | Minta pilih ulang, tidak membuat order | unit |

### C. Pembersihan menu lama

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| C-01 | `/produk` | Inline keyboard angka, bukan reply keyboard | unit |
| C-02 | `/angka` | Diarahkan ke `/start`, tidak membuat keyboard baru | unit |
| C-03 | `Sembunyikan` | Tidak mengirim tombol `/angka` | unit |
| C-04 | `/mode`, `/health`, `/prod`, `/sandbox` | Nonaktif di chat (dikelola CLI) | unit |
| C-05 | `/cekstatus` | Dialihkan ke dashboard, bukan layar lama | unit |
| C-06 | Dashboard dibuka setelah reply keyboard lama | `remove_keyboard: True` | unit |

### D. Status proaktif

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| D-01 | Webhook `Sukses` | Bot kirim pesan status ke chat order | unit |
| D-02 | Webhook `Gagal` | Pesan gagal + `[Coba Lagi] [Menu Utama]` | unit |
| D-03 | Webhook duplikat | Tidak ada notifikasi ganda | unit |
| D-04 | Webhook invoice asing | Tidak crash, tidak kirim ke chat lain | unit |
| D-05 | Webhook saat bot tidak punya sender | Tetap update store, tanpa error | unit |

### E. Katalog besar

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| E-01 | 25 produk | Tombol halaman `[1/3] [Berikutnya]` | unit |
| E-02 | Pindah halaman | Nomor tetap memetakan produk yang benar | unit |
| E-03 | Cari produk | `/produk <kata>` menampilkan hasil + tombol | unit |
| E-04 | 10 nama produk panjang | Pesan tetap < 4096 karakter | unit |
| E-05 | Produk habis di halaman terakhir | Tombol `Berikutnya` tidak muncul | unit |

### F. Ketahanan dan performa

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| F-01 | 10x `/start` dalam 30 detik | Cek saldo provider maksimal sekali per jendela | unit |
| F-02 | Provider lambat | Loading dikirim, lalu hasil | unit |
| F-03 | Cek saldo gagal setelah pernah sukses | Saldo terakhir + label waktu | unit |
| F-04 | `sendMessage` gagal di layar sukses | Dicoba ulang, tidak menggandakan konfirmasi | unit |

### G. Harness E2E

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| G-01 | `topup-expired` | Layar kedaluwarsa + tombol buat baru | e2e |
| G-02 | `topup-error` | Provider error -> `blocked`, state bersih | e2e |
| G-03 | `topup-doubletap` | Satu tiket | e2e |
| G-04 | `topup-restart` | Tiket tetap bisa dicek setelah restart | e2e |
| G-05 | `purchase-review` | Review -> buat -> status | e2e |
| G-06 | `--report` | Artefak JSON/Markdown hasil harness | e2e |
| G-07 | `--scenario all` | Semua skenario berurutan, ringkasan lulus/gagal | e2e |

### H. Infrastruktur test

| ID | Skenario | Harapan | Jenis |
| --- | --- | --- | --- |
| H-01 | Coverage | Laporan coverage per modul, ambang minimal | infra |
| H-02 | CI | GitHub Actions menjalankan `python -m unittest` | infra |
| H-03 | Marker | `slow` dan `real` dipisah agar suite cepat | infra |
| H-04 | Waktu deterministik | `sleep` diganti fake clock di test lambat | infra |
| H-05 | Kontrak keyboard | Validator skill dipakai untuk alur beli dan status | infra |

## 6. Rencana Pengerjaan (TDD)

Urutan dipilih dari risiko tertinggi: uang dan kebuntuan dulu.

### Task 1 - Recovery layar deposit (P0)

Test merah: `tests/test_deposit_dead_end_recovery_tdd.py` (9 test, R-01..R-09).

Implementasi:
- Tambah helper `deposit_recovery_keyboard(...)` dengan variasi aksi.
- Kirim markup pada lima layar buntu dan tiga layar error validasi.
- Pastikan setiap `callback_data` <= 64 byte (validator skill).

Kriteria selesai: tidak ada lagi `reply_markup = None` pada layar deposit.

### Task 2 - Bersihkan menu lama (P0)

Test merah: `tests/test_legacy_menu_removal_tdd.py` (6 test, C-01..C-06).

Implementasi:
- `/produk` memakai inline keyboard yang sama dengan dashboard.
- `/angka` dan `Sembunyikan` tidak lagi membuat reply keyboard.
- `/mode`, `/health`, `/prod`, `/sandbox` membalas satu pesan pengalihan ke
  dashboard (atau nonaktif total - butuh keputusan user).
- Dashboard mengirim `remove_keyboard: True`.

Catatan: `test_sandbox_ui_backend.py` dan `test_telegram_store.py` masih
mengunci label `Sembunyikan`; test itu ikut diperbarui.

### Task 3 - Review sebelum beli (P1)

Test merah: `tests/test_purchase_review_tdd.py` (6 test, B-01..B-06).

Implementasi:
- State `pending_purchase` per chat (produk, nomor, harga, waktu).
- Layar review + tombol `Buat Pesanan` / `Batal`.
- Idempotensi double tap memakai mekanisme dedupe order yang sudah ada.
- Order sukses mengirim `[Cek Status] [Menu Utama]`.

### Task 4 - Notifikasi status dari webhook (P1)

Test merah: `tests/test_webhook_notification_tdd.py` (5 test, D-01..D-05).

Implementasi:
- `WebhookServer` menerima callback `on_update(invoice, status)`.
- Bot mengirim pesan ke `chat_id` order, dengan dedupe per invoice+status.
- Kegagalan kirim tidak menggagalkan respons webhook.

### Task 5 - Katalog berpaginasi (P1)

Test merah: `tests/test_catalog_pagination_tdd.py` (5 test, E-01..E-05).

Implementasi:
- State halaman per chat; tombol `Sebelumnya` / `Berikutnya`.
- Pemetaan nomor -> produk memakai offset halaman.
- Guard panjang pesan 4096.

### Task 6 - Throttle dan fallback saldo (P1)

Test merah: `tests/test_balance_throttle_tdd.py` (4 test, F-01..F-04).

Implementasi:
- Cache saldo per chat 15-30 detik; paksa refresh hanya saat cek tiket.
- Simpan saldo terakhir + timestamp untuk fallback saat provider error.

### Task 7 - Perluas harness E2E (P2)

Test merah: `e2e/tests/test_sandbox_flow_extended.py` (7 test, G-01..G-07).

Implementasi:
- Skenario baru di `e2e/sandbox_flow.py`.
- `--report` menulis artefak ke `modules/telegram_store/documents/`.
- `--scenario all` menjalankan semua dan merangkum.

### Task 8 - Infrastruktur test (P2)

Test merah: tidak ada test produk; verifikasi lewat perintah.

Implementasi:
- `pip install coverage` (atau `pytest-cov`) dan dokumentasikan perintahnya.
- Workflow `.github/workflows/telegram-store-tests.yml`.
- Marker pytest + fake clock untuk test lambat.

## 7. Optimasi Simulasi yang Sudah Bisa Dilakukan Sekarang

Tanpa menunggu task di atas:

1. Jalankan `pytest` (49 detik) alih-alih `unittest` (68-83 detik) untuk
   iterasi cepat; `unittest` tetap dipakai sebagai gate akhir.
2. Jalankan `simulate_topup --no-credit` untuk memastikan layar pending tidak
   regresi tanpa menyentuh provider.
3. Pisahkan test `real` dengan `DIGIFLAZZ_REAL_TESTS=1` agar suite default
   tetap cepat.
4. Gunakan `--scenario` spesifik pada harness agar tidak mengulang semua alur.

## 8. Keputusan yang Dibutuhkan User

1. Command lama (`/mode`, `/health`, `/prod`, `/sandbox`, `/cekstatus`,
   `/perintah`) mau dinonaktifkan total, atau tetap ada sebagai jalur admin?
2. Apakah alur beli perlu layar konfirmasi sebelum transaksi dikirim ke
   provider? (Rekomendasi: ya, karena menyangkut saldo nyata.)
3. Notifikasi status dari webhook: kirim ke chat order atau cukup lewat
   `/status` manual?
4. Katalog: paginasi atau pencarian kata kunci lebih dulu?

## 9. Definisi Selesai

- Semua task P0 selesai dan test-nya hijau.
- Tidak ada layar bot yang mengirim `reply_markup = None` pada state yang
  butuh aksi lanjut.
- Menu lama tidak lagi bisa memunculkan keyboard angka dari jalur mana pun.
- `python -m unittest` hijau dan coverage tercatat.
- Setiap task di-commit terpisah setelah izin user.
