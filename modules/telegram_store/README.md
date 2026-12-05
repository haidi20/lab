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

## Perintah bot

- `/start`, `/help`, atau `/bantuan`: menampilkan menu tombol interaktif.
- `/produk [kata kunci]`: cari produk; nomor produk muncul di keyboard bawah kolom input dan bisa disembunyikan dengan tombol `Sembunyikan`. Gunakan tombol `Tampilkan angka` atau `/angka` untuk memunculkannya lagi.
- Membeli produk: buka `/produk`, pilih nomor produk, lalu kirim nomor/id tujuan.
- `/cekstatus` atau `/status`: tampilkan saldo Digiflazz dan cek transaksi terakhir di chat; tambahkan `<invoice>` untuk memeriksa invoice tertentu. Hasil status punya tombol Refresh.
- `/tambahsaldo` (alias `/saldo`): buat tiket deposit Digiflazz dengan pilihan nominal dan bank.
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
