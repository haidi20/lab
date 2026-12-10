# Telegram Digiflazz Store

Modul bot Telegram untuk toko digital yang terhubung ke Digiflazz sebagai buyer/reseller.

## Konfigurasi

Tambahkan nilai berikut ke `.env`:

```env
TELEGRAM_BOT_TOKEN=token-bot-telegram
TELEGRAM_BOT_USERNAME=@hn_assistent_bot
DIGIFLAZZ_USERNAME=username-digiflazz
DIGIFLAZZ_API_KEY=api-key-digiflazz
DIGIFLAZZ_DEVELOPMENT_KEY=development-key-dari-dashboard-sandbox
DIGIFLAZZ_SANDBOX_USERNAME=username-akun-sandbox
DIGIFLAZZ_TESTING=false
# Opsional: egress lewat proxy ber-IP terdaftar (mengatasi rc=45)
DIGIFLAZZ_PROXY_URL=
STORE_MARKUP_PERCENT=0
TRELLO_API_KEY=trello-api-key
TRELLO_TOKEN=trello-token
TRELLO_PROGRESS_LIST_ID=trello-progress-list-id
HERMES_HOME=C:\Users\nhaid\AppData\Local\hermes
HERMES_LIVE_INTERVAL_SECONDS=20
HERMES_LIVE_DURATION_SECONDS=60
HERMES_CHAT_TIMEOUT_SECONDS=900
HERMES_WORKDIR=D:\projects\klinik-git
HERMES_PROVIDER_BASE_URL=http://127.0.0.1:20128/v1
HERMES_PROVIDER_API_KEY=provider-key
HERMES_PROVIDER_MODEL=cd
LIMO_ROUTER_BASE_URL=https://limo-router-endpoint/v1
LIMO_ROUTER_API_KEY=limo-api-key
LIMO_ROUTER_MODEL=nama-model
NILOVR_BASE_URL=https://platform.nilovr.com/v1
NILOVR_API_KEY=nilovr-api-key
NILOVR_MODEL=nama-model
NOCTA_BASE_URL=https://nocta-endpoint/v1
NOCTA_API_KEY=nocta-api-key
NOCTA_MODEL=nama-model
MAHI_CENTER_BASE_URL=https://api2.mahicenter.cloud/v1
MAHI_CENTER_API_KEY=mahi-api-key
MAHI_CENTER_MODEL=nama-model
TIP_ROUTER_BASE_URL=https://tiprouter-endpoint/v1
TIP_ROUTER_API_KEY=tiprouter-api-key
TIP_ROUTER_MODEL=nama-model
MAZOV_BASE_URL=https://mazov.site/v1
MAZOV_API_KEY=mazov-api-key
MAZOV_MODEL=nama-model
```

Jangan commit `.env` berisi kredensial asli.

## Menjalankan bot

```bash
python -m modules.telegram_store
```

Saat bot dijalankan, daftar perintah otomatis didaftarkan ke Telegram
melalui `setMyCommands`, sehingga tombol menu dan saran perintah muncul
di aplikasi Telegram.

`setMyCommands` didaftarkan ke tiga scope sekaligus: `default`,
`all_private_chats`, dan `all_group_chats`. Telegram memprioritaskan scope
yang lebih spesifik, jadi kalau hanya scope `default` yang diperbarui, menu
lama yang tersimpan di scope `all_private_chats`/`all_group_chats` akan terus
tampil. Setiap kali daftar perintah berubah, ketiga scope harus ditimpa
(lihat `TelegramStoreBot.COMMAND_SCOPES` dan
`tests/test_command_scopes.py`).

## Diagnosa koneksi Digiflazz

```powershell
python -m modules.telegram_store.diagnose            # read-only
python -m modules.telegram_store.diagnose --deposit  # ikut buat tiket uji
```

Output memisahkan `egress-ip`, `cek-saldo`, `price-list`, dan `deposit`,
lalu menuliskan langkah perbaikan. `rc=45` "IP Anda tidak kami kenali"
berarti signature sudah benar tetapi IP publik belum di-whitelist; `rc=41`
"Signature Anda salah" berarti kredensial/key salah untuk endpoint.

## Perintah bot

Daftar perintah yang didaftarkan ke Telegram sengaja minimal:

- `/start`: dashboard utama. Satu pesan berisi **saldo** di atas, lalu
  **pilihan produk** bernomor (tombol `1`..`10`) di bawahnya, plus tombol
  `Daftar Produk` dan `Tambah Saldo`.
- `/produk [kata kunci]`: cari produk; nomor produk muncul di keyboard bawah
  kolom input dan bisa disembunyikan dengan tombol `Sembunyikan`.
- `/tambahsaldo` (alias `/saldo`): buat tiket deposit Digiflazz dengan pilihan
  nominal dan bank.

Perintah lama `perintah`, `angka`, `cekstatus`, `mode`, `health`, `prod`, dan
`sandbox` sudah dihapus dari menu Telegram. Handler internalnya masih ada
untuk kompatibilitas pesan lama, tetapi tombol menu lama otomatis diganti
dengan dashboard terbaru saat ditekan. `/help` dan `/bantuan` membuka
dashboard yang sama dengan `/start`.

- Membeli produk: pilih nomor pada dashboard `/start` (atau buka `/produk`),
  lalu kirim nomor/id tujuan.
- `/ceksaldo <tiket>`: cek apakah dana deposit sudah masuk ke saldo Digiflazz.
- `/hermes`, `/starthermes`, atau `/statushermes`: lihat kartu Trello di
  progress, checklist-nya, dan status cron Hermes.
- `/hermeslive` atau `/livehermes`: mulai monitoring realtime. Bot mengirim
  pesan baru hanya saat kartu, checklist, status cron, atau log aktivitas
  Hermes berubah. Status memuat proses `Berpikir`, `Analisa`, dan `Proses`.
  Sesi berjalan 1 menit, memeriksa tiap 5 detik, lalu berhenti otomatis.
- `/hermesstop` atau `/stophermes`: hentikan monitoring realtime.
- `/hubungihermes <pertanyaan>` atau `/tanyahermes <pertanyaan>`: kirim
  pertanyaan ke Hermes dan memulai mode komunikasi. Setelah itu, pesan biasa
  tanpa slash otomatis dikirim ke Hermes sampai mode ditutup. Hermes menerima
  konteks status terbaru. Mode ini memakai akses penuh Hermes dengan
  `--yolo`, jadi Hermes boleh menjalankan perubahan sesuai permintaan.
  Kalau gateway Hermes terkunci sesi Windows, bot memakai fallback provider
  Hermes; fallback ini hanya menjawab teks dan tidak menjalankan tool.
Penyedia fallback tambahan bisa diisi lewat `LIMO_ROUTER_*`, `NILOVR_*`,
`NOCTA_*`, `MAHI_CENTER_*`, `TIP_ROUTER_*`, atau `MAZOV_*`. Bot memakai
provider pertama yang aktif jika provider utama gagal.
- `/akhirihermes` atau `/tutuphermes`: akhiri mode komunikasi Hermes.

Tombol menu di pesan `/start` memicu perintah yang sama melalui
callback query, jadi pengguna bisa memilih fitur tanpa mengetik.

Menu `Status Hermes` dan `Hermes Live` hanya aktif kalau `TRELLO_API_KEY`
dan `TRELLO_TOKEN` sudah diisi. Kalau belum, bot tetap jalan dan menampilkan
pesan bahwa fitur belum tersedia.

## Catatan

Transaksi memakai alur buyer Digiflazz: SKU produk dikirim ke Digiflazz dengan `ref_id` invoice internal. Harga jual bisa dinaikkan dengan `STORE_MARKUP_PERCENT`. Mode `DIGIFLAZZ_TESTING=true` hanya untuk pengujian sandbox Digiflazz. Sandbox memakai pasangan `DIGIFLAZZ_SANDBOX_USERNAME` + `DIGIFLAZZ_DEVELOPMENT_KEY` dan tidak pernah memakai `DIGIFLAZZ_API_KEY`; bila kredensial sandbox kosong, mode sandbox menolak aktif alih-alih diam-diam memakai kredensial production. Opsi `DIGIFLAZZ_SANDBOX_ALLOW_PRODUCTION_USERNAME=true` hanya untuk kondisi khusus dan tetap memakai development key, bukan API key production. Semua test real berjalan di sandbox (`DIGIFLAZZ_REAL_TESTS=1`) dan tidak menyentuh production.

## Mengganti mode sandbox/production

Gunakan CLI kecil berikut (tanpa membuka Telegram):

```bash
python -m modules.telegram_store.mode           # lihat mode aktif
python -m modules.telegram_store.mode sandbox   # pindah ke sandbox
python -m modules.telegram_store.mode prod      # pindah ke production
```

Perintah ini:

1. memvalidasi kredensial yang dibutuhkan di `.env`
   (`DIGIFLAZZ_DEVELOPMENT_KEY` + `DIGIFLAZZ_SANDBOX_USERNAME` untuk sandbox,
   `DIGIFLAZZ_USERNAME` + `DIGIFLAZZ_API_KEY` untuk production),
2. menulis ulang hanya baris `DIGIFLAZZ_TESTING` (komentar dan baris lain
   dipertahankan),
3. menulis marker `modules/telegram_store/data/reload.request`, lalu
4. menunggu log `bot mode=<mode>` muncul (bot restart lewat supervisor).

Ganti ke production selalu meminta konfirmasi karena memakai dana nyata.
Jika supervisor tidak berjalan, marker tetap ditulis tetapi bot yang sedang
jalan akan mengabaikannya sampai dijalankan ulang.

## Mode sandbox dan label

Saat `DIGIFLAZZ_TESTING=true`, bot berjalan di mode sandbox dan setiap pesan
keluar diawali label `🧪 MODE SANDBOX`. Profil bot juga diisi deskripsi
sandbox lewat `setMyShortDescription` dan `setMyDescription` saat start,
sehingga label terlihat sebelum pengguna mengirim pesan.

Mode sandbox bersifat terkunci secara default: tidak ada tombol atau
perintah ganti mode di Telegram. Gunakan CLI
`python -m modules.telegram_store.mode` untuk berpindah mode. Bila
`TELEGRAM_STORE_ALLOW_MODE_SWITCH=true`, `/prod` dan `/sandbox` masih bisa
dipakai lewat pesan manual (tidak muncul di menu). Pengaturan ini tidak
mengubah kredensial: sandbox tetap memakai `DIGIFLAZZ_DEVELOPMENT_KEY`.


## Auto-reload dan menu lama

Saat dijalankan lewat `python -m modules.telegram_store.supervisor`, supervisor
menandai proses anak dengan `TELEGRAM_STORE_SUPERVISED=1`. Bot memeriksa
fingerprint paket setiap siklus polling; jika file di disk berubah, bot keluar
dengan kode 75 dan supervisor langsung menyalakan ulang proses baru tanpa
memakai jatah restart crash. Jadi setelah kode diperbarui, bot tidak lagi
stuck menjalankan menu lama dari memori. Matikan dengan
`TELEGRAM_STORE_AUTO_RELOAD=false` bila perlu.

Tombol inline dari versi bot lama tetap tersimpan di riwayat chat. Saat
tombol seperti `Beli Produk` atau `Prod` (ketika mode sandbox terkunci)
ditekan, bot menulis ulang markup pesan itu lewat `editMessageReplyMarkup`
menjadi menu terbaru, lalu membalas dengan menu baru. `/beli` tanpa argumen
juga diarahkan ke menu Daftar Produk, bukan lagi menampilkan format lama.
