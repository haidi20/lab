# Alur Telegram Store

## Ringkasan

Bot Telegram ini menghubungkan user dengan katalog produk Digiflazz. Mode transaksi dapat dipilih antara `Production` dan `Sandbox`. Harga produk yang ditampilkan sudah menggunakan **PPN 11%** sebelum markup.

## Alur Pengguna

### 1. Mulai Bot

1. User mengirim `/start` atau menekan tombol **Mulai**.
2. Bot menampilkan menu tombol:
   - **Mulai**
   - **Daftar Produk**
   - **Cek Status**
   - **Tambah Saldo**
   - **Mode Transaksi**
   - **Prod**
   - **Sandbox**
   - **Daftar Perintah**

### 2. Melihat Produk

1. User mengirim `/produk` atau menekan **Daftar Produk**.
2. Bot mengambil daftar produk dari Digiflazz.
3. Bot menyaring produk:
   - Free Fire tidak ditampilkan.
   - Produk seluler hanya menampilkan Telkomsel.
   - Produk non-seluler seperti PLN, games, voucher, dan e-money tetap tampil.
4. Bot mengurutkan produk:
   1. PLN.
   2. PDAM, jika tersedia.
   3. Telkomsel.
   4. Produk lain.
5. Bot menampilkan:
   - Daftar produk bernomor.
   - SKU dan harga final.
   - Tombol inline untuk tiap produk.
6. User bisa:
   - Menekan tombol produk.
   - Mengirim nomor produk, misalnya `1`.

### 3. Memilih Nomor Produk Secara Manual

1. Setelah `/produk`, user mengirim angka.
2. Bot mengonversi angka menjadi produk sesuai urutan tampilan.
3. Bot menampilkan:
   - Nama produk.
   - SKU.
   - Harga final dengan PPN dan markup.
4. Bot meminta nomor tujuan.

### 4. Membeli Produk

Ada dua cara.

#### Cara tombol atau angka

1. User memilih produk.
2. Bot meminta nomor tujuan.
3. User mengirim nomor tujuan.
4. Bot membuat order ke Digiflazz.
5. Bot menyimpan order lokal berdasarkan invoice.
6. Bot mengirim ringkasan:
   - Invoice.
   - Produk.
   - Status awal.

### 5. Menambah Saldo

1. User mengirim `/tambahsaldo` (alias `/saldo`) atau menekan **Tambah Saldo**.
2. Bot menampilkan:
   - Mode aktif.
   - Saldo Digiflazz saat ini.
   - Pilihan nominal: `Rp 200.000`, `Rp 500.000`, `Rp 1.000.000`, `Rp 2.000.000`.
3. User memilih nominal, atau menekan **Input Nominal** lalu mengirim nominal manual (minimal Rp 200.000).
4. Bot menampilkan pilihan bank sesuai mode.
5. User memilih bank dan mengirim nama pemilik rekening.
6. Bot memanggil API deposit Digiflazz.
7. Digiflazz membuat tiket deposit.
8. Bot menampilkan:
   - Metode pembayaran.
   - Bank.
   - Nomor VA atau rekening tanpa spasi agar mudah disalin.
   - Nominal transfer.
   - Berita transfer atau kode unik.
9. Bot menyimpan saldo sebelum deposit dan menampilkan tombol **Cek Saldo Masuk**.
10. Setelah transfer, user menekan tombol tersebut atau mengirim `/ceksaldo <tiket>`.
11. Bot membandingkan saldo sekarang dengan `balance_before + nominal`. Jika sudah masuk, tiket berstatus `Sukses` dan bot menampilkan **Saldo Berhasil Ditambahkan** beserta saldo terbaru.

Konfirmasi bersifat idempotent: menekan tombol lagi hanya menampilkan bahwa deposit sudah dikonfirmasi tanpa memanggil ulang cek saldo.

Digiflazz tidak menyediakan QRIS pada endpoint deposit, jadi bot menggunakan bank transfer atau Virtual Account.

### 6. Memeriksa Status Transaksi dan Saldo

1. User mengirim `/cekstatus` atau `/cekstatus invoice`.
2. Bot menampilkan saldo Digiflazz saat ini; jika gagal, tampil `tidak tersedia`.
3. Bot membaca order lokal.
4. Bot mengirim permintaan status ke Digiflazz.
5. Jika provider memberikan status baru, bot memperbarui data order lokal.
6. Bot menampilkan:
   - Saldo Digiflazz.
   - Invoice.
   - Status terbaru.
   - Pesan provider.

### 7. Mengganti Mode

1. `/prod` mengaktifkan production key.
2. `/sandbox` mengaktifkan development key.
3. `/mode` menampilkan mode aktif.
4. Sandbox menggunakan flag testing pada transaksi.
5. Semua pengujian otomatis wajib memakai sandbox.

## Alur Teknis

```text
Telegram User
  -> Bot Telegram
    -> TelegramStoreBot
      -> TelegramStoreService
        -> DigiflazzClient
          -> Digiflazz API
```

## Status Dan Penyimpanan

- Saat ini order disimpan di `InMemoryOrderStore`.
- Data hilang jika bot direstart.
- Invoice dibuat otomatis dengan format `HN-YYYYMMDDHHMMSS-RANDOM`.
- Status order bisa diperbarui melalui `/cekstatus`.

## Kebutuhan Lanjutan

Untuk production yang stabil, sistem sebaiknya pindah ke database:

- `users`
- `orders`
- `deposit_tickets`
- `order_events`

This memudahkan audit transaksi, retry, dan sinkronisasi webhook Digiflazz.
