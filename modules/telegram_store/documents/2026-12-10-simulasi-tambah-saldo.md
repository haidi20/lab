# Simulasi Alur Tambah Saldo - Pilih Menu sampai Saldo Muncul di Info User

Tanggal: 2026-12-10
Modul: `modules/telegram_store`
Skill acuan: `.agents/skills/telegram-bot-ux` (journey, recovery, microcopy) dan
`.agents/skills/telegram-bot-keyboards-ui` (kontrak `callback_data` 1-64 byte).

## 1. Baseline dan Konteks

| Item | Nilai |
| --- | --- |
| Framework bot | Python `TelegramStoreBot` + Bot API polling (`sendMessage`, `editMessageReplyMarkup`, `answerCallbackQuery`) |
| Konteks chat | Private chat, satu user per `chat_id` |
| Bahasa | Indonesia |
| Mode | `sandbox` (label `MODE SANDBOX` selalu tampil di setiap pesan) |
| Provider | Deterministik untuk simulasi; Digiflazz sandbox untuk harness real |
| Batas tombol | `callback_data` 1-64 byte UTF-8 |

Sumber kebenaran state:

- Saldo: `service.digiflazz.balance()` (dibaca ulang setiap layar).
- Tiket deposit: tabel `deposits` di SQLite (`status`, `amount`,
  `balance_before`, `balance_after`).
- Produk: katalog dari `service.list_products()`.

## 2. Peta Layar (Flow Review)

| View / state | User goal | Message / fields | Action + role | Authorized transition | Failure / recovery |
| --- | --- | --- | --- | --- | --- |
| `/start` dashboard | Lihat saldo dan mulai beli | `MODE SANDBOX`, `<b>Saldo</b>`, daftar produk bernomor | Tombol angka (pilih produk), `Daftar Produk`, `Tambah Saldo` | Angka -> pilih produk; `Tambah Saldo` -> menu nominal | Cek saldo gagal -> `<b>tidak tersedia</b>`; produk gagal -> pesan error, tombol tetap ada |
| Tambah Saldo | Pilih nominal | `<b>Tambah Saldo</b>`, `Mode: Sandbox`, `Saldo saat ini`, 4 nominal + `Input Nominal` | Nominal (primary choice), `Input Nominal` | Nominal -> `<b>Pilih Bank</b>` | Nominal manual < Rp 200.000 ditolak, flow tetap aktif |
| Pilih Bank | Pilih kanal transfer | `<b>Pilih Bank</b>`, nominal deposit | `Flip`, `ShopeePay` (sandbox) | Bank -> minta nama pemilik rekening | Tidak ada bank valid -> tidak ada tiket dibuat |
| Nama pemilik | Konfirmasi identitas transfer | `<b>Deposit Rp 200.000</b>`, `Bank: Flip` | Kirim teks nama | Nama -> `<b>Tiket Deposit Dibuat</b>` | Nama kosong ditolak; provider error -> `Deposit gagal dibuat`, state dibersihkan |
| Tiket deposit | Transfer dan cek dana | Nomor VA, nominal, berita transfer | `Cek Saldo Masuk`, `Menu Utama` | `Cek Saldo Masuk` -> pending/success | `Menu Utama` keluar tanpa kehilangan tiket |
| Saldo Belum Masuk | Tunggu dana masuk | Nominal, saldo saat ini, saldo minimal diharapkan | `Cek Saldo Masuk`, `Menu Utama` | Cek ulang -> success | Tombol cek ulang selalu dikirim ulang (tidak hilang) |
| Saldo Berhasil Ditambahkan | Lihat hasil dan lanjut | Nominal, `Saldo sekarang` | `Daftar Produk`, `Tambah Saldo Lagi`, `Menu Utama` | `Menu Utama` -> dashboard dengan saldo baru | Tiket sudah `Sukses` -> cek ulang idempotent (`Deposit Sudah Dikonfirmasi`) |
| `/start` setelah top-up | Pastikan saldo masuk ke info user | `<b>Saldo</b>` berisi saldo baru, lalu `<b>Pilih Produk</b>` | Sama seperti dashboard | — | Saldo tetap `Rp 0` berarti konfirmasi belum terjadi |

Aturan yang diverifikasi:

- Setiap layar punya jalan keluar (`Menu Utama`) atau langkah lanjut.
- Konfirmasi sukses hanya muncul setelah saldo provider benar-benar naik,
  bukan setelah tombol ditekan.
- Tombol lama yang sudah dihapus (`/beli`, `/mode`, `/cekstatus`, `/health`,
  `/prod`, `/sandbox`, `/angka`, `/perintah`) ditolak/di-refresh oleh
  `_refresh_stale_menu`, dan menu baru tidak pernah merendernya.
- Tidak ada tombol `Beli` di seluruh alur.

## 3. Transkrip Simulasi Deterministik

Perintah:

```powershell
python -m modules.telegram_store.e2e.simulate_topup
python -m modules.telegram_store.e2e.simulate_topup --json
python -m modules.telegram_store.e2e.simulate_topup --no-credit   # tetap pending
```

Transkrip nyata dari handler bot (bukan mock tampilan), saldo awal `Rp 0`,
deposit `Rp 200.000`:

```text
=== start ===
🧪 MODE SANDBOX

Selamat datang di @hn_assistent_bot.

<b>Saldo</b>
<code>Rp 0</code>

<b>Pilih Produk</b>
1. <b>Telkomsel 10.000</b>
   TELKOMSEL • Pulsa
   <code>tsel10</code> • Rp 10.545

Silakan pilih nomor produk pada tombol di bawah.
tombol: 1 | Daftar Produk | Tambah Saldo

=== tambahsaldo ===
🧪 MODE SANDBOX

<b>Tambah Saldo</b>

Mode: <b>Sandbox</b>
Saldo saat ini: <code>Rp 0</code>

Pilih nominal deposit:
• Rp 200.000
• Rp 500.000
• Rp 1.000.000
• Rp 2.000.000

Minimal deposit Digiflazz adalah Rp 200.000.
tombol: Rp 200.000 | Rp 500.000 | Rp 1.000.000 | Rp 2.000.000 | Input Nominal

=== nominal ===
🧪 MODE SANDBOX

<b>Pilih Bank</b>

Deposit: <b>Rp 200.000</b>
tombol: Flip | ShopeePay

=== bank ===
🧪 MODE SANDBOX

<b>Deposit Rp 200.000</b>

Bank: <b>Flip</b>
Kirim nama pemilik rekening.

=== ticket ===
🧪 MODE SANDBOX

<b>Tiket Deposit Dibuat</b>

Metode: <b>Virtual Account</b>
Bank: <code>Flip</code>
Nomor: <code>880812345678</code>
Nominal transfer: <code>Rp 200.000</code>
Berita transfer: <code>DEP-SIM-1</code>

Transfer tepat sesuai nominal dan isi berita transfer di atas.
tombol: Cek Saldo Masuk | Menu Utama

=== check-pending ===
🧪 MODE SANDBOX

<b>Saldo Belum Masuk</b>

Nominal: <code>Rp 200.000</code>
Saldo saat ini: <code>Rp 0</code>
Saldo minimal yang diharapkan: <code>Rp 200.000</code>

Tunggu beberapa saat lalu tekan Cek Saldo Masuk lagi.
tombol: Cek Saldo Masuk | Menu Utama

=== check-success ===
🧪 MODE SANDBOX

<b>Saldo Berhasil Ditambahkan</b>

Nominal: <code>Rp 200.000</code>
Saldo sekarang: <code>Rp 200.000</code>
tombol: Daftar Produk | Tambah Saldo Lagi | Menu Utama

=== start-after ===
🧪 MODE SANDBOX

Selamat datang di @hn_assistent_bot.

<b>Saldo</b>
<code>Rp 200.000</code>

<b>Pilih Produk</b>
1. <b>Telkomsel 10.000</b>
   TELKOMSEL • Pulsa
   <code>tsel10</code> • Rp 10.545

Silakan pilih nomor produk pada tombol di bawah.
tombol: 1 | Daftar Produk | Tambah Saldo
```

Kesimpulan simulasi: saldo `Rp 0` -> deposit `Rp 200.000` -> konfirmasi
`Saldo Berhasil Ditambahkan` -> `/start` menampilkan `<b>Saldo</b>
<code>Rp 200.000</code>` di info user, dengan daftar produk di bawahnya.

## 4. Bukti Test Otomatis

| Test file | Jumlah | Cakupan |
| --- | --- | --- |
| `tests/test_topup_dashboard_flow_tdd.py` | 3 | `/start` -> Tambah Saldo -> tiket -> pending -> sukses -> saldo di dashboard; beli setelah top-up |
| `tests/test_deposit_ux_recovery_tdd.py` | 5 | Setiap layar punya retry/escape; batas 64 byte; sukses -> dashboard saldo baru |
| `tests/test_skill_keyboard_contract_tdd.py` | 2 | Validator resmi skill menerima seluruh markup alur dan menolak markup rusak |
| `e2e/tests/test_sandbox_flow.py` | 16 | Skenario `topup` (real harness): sukses, blocked provider, tanpa menu Beli |
| `e2e/tests/test_simulate_topup.py` | 6 | Transkrip simulasi: urutan layar, label sandbox, saldo sebelum produk, retry, konfirmasi, saldo akhir |

Status: `python -m unittest` -> **1290 tests, 13 skipped, OK**.

## 5. Hasil Harness Real Sandbox (provider Digiflazz)

Perintah:

```powershell
python -m modules.telegram_store.e2e.sandbox_flow --scenario topup
```

| Skenario | Hasil | Bukti |
| --- | --- | --- |
| `topup` | `blocked` | Dashboard `MODE SANDBOX` + `<b>Saldo</b> Rp 0` tampil, menu nominal dan bank tampil, lalu provider menolak pembuatan tiket: `IP Anda tidak kami kenali: 140.213.10.207` |

Preflight provider juga melaporkan `Signature Anda salah` untuk price list
sandbox. Artinya alur bot benar sampai titik pembuatan tiket, tetapi IP publik
mesin ini belum terdaftar di dashboard Digiflazz dan development key price list
belum valid. Konfirmasi saldo akhir tidak bisa terjadi lewat provider nyata
sampai kedua hal itu dibereskan; logika konfirmasi dibuktikan oleh provider
deterministik (bagian 3 dan 4).

Tindakan yang dibutuhkan agar harness real bisa `ok` penuh:

1. Daftarkan IP publik mesin (`140.213.10.207` atau IP saat dijalankan) di
   dashboard Digiflazz untuk akun sandbox.
2. Pastikan `DIGIFLAZZ_DEVELOPMENT_KEY` valid untuk endpoint price list sandbox.
3. Untuk konfirmasi saldo nyata, transfer dana sandbox sesuai tiket, atau
   minta endpoint simulasi saldo dari Digiflazz.

## 6. Cara Menjalankan Ulang

```powershell
# Simulasi deterministik (aman, tanpa jaringan)
python -m modules.telegram_store.e2e.simulate_topup

# Test kontrak UI dan alur top-up
python -m unittest modules.telegram_store.e2e.tests.test_simulate_topup `
  modules.telegram_store.tests.test_topup_dashboard_flow_tdd `
  modules.telegram_store.tests.test_deposit_ux_recovery_tdd `
  modules.telegram_store.tests.test_skill_keyboard_contract_tdd -v

# Harness real sandbox
python -m modules.telegram_store.e2e.sandbox_flow --scenario menu --scenario topup
```

## 7. Sisa Pemeriksaan Live Client

- Rendering tombol berwarna dan posisi tombol di klien Telegram Android/iOS/Desktop
  belum diverifikasi visual (sesuai aturan repo: tanpa screenshot).
- Perilaku tombol lama yang masih tersimpan di riwayat chat diverifikasi lewat
  kode `_refresh_stale_menu` dan test, bukan lewat chat nyata.
