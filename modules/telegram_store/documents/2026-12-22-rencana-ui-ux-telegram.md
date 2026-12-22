# Rencana UI/UX Bot Telegram `@hn_assistent_bot`

Tanggal: 2026-12-22
Lingkup: antarmuka bot Telegram toko digital (chat pribadi), bukan website toko.
Acuan skill: `telegram-bot-ux`, `telegram-bot-keyboards-ui`, `emotion-ui-ux`,
`web-design-guidelines`, `find-skills`.
Status: rencana. Belum ada perubahan kode pada dokumen ini.

---

## 0. Ringkasan keputusan

1. UI ini milik bot Telegram. Seluruh layar hidup **di dalam aplikasi Telegram**,
   jadi tidak ada kontrol penuh atas warna, sudut, bayangan, atau animasi bubble.
   Yang bisa kita atur hanya: teks pesan (HTML), susunan tombol, `style` tombol,
   ikon custom emoji, dan — pada versi Bot API terbaru — widget HTML di dalam
   bubble serta Mini App.

2. Rekomendasi bertahap:
   - **Fase A (chat-native, bisa mulai sekarang):** rapikan informasi, label
     tombol, alur, paginasi, status loading, dan konfirmasi sebelum pesanan.
     Ini menyelesaikan sebagian besar keluhan UX tanpa aset atau izin baru.
   - **Fase B (widget):** satu layar percobaan dengan animasi CSS sungguhan di
     dalam bubble. Terbatas 4 KB terkompresi.
   - **Fase C (Mini App):** animasi ikon penuh, interaktif, memakai Emotion.
     Butuh domain HTTPS dan pendaftaran Mini App di BotFather.

3. Ada satu keputusan pemilik repo yang memblokir Fase B: **Emotion tidak muat
   di dalam widget** (lihat 3.4). AGENTS.md melarang memakai cara styling lain
   tanpa keputusan baru dari pemilik repo, jadi Fase B menunggu keputusan itu.

4. Setiap produk menampilkan **satu angka rupiah saja, yaitu harga jual**.
   Nominal yang menempel di nama produk ("PLN 20.000") diperlakukan sebagai
   bagian nama, ditulis ringkas ("PLN 20K"), dan tidak pernah disajikan sebagai
   harga kedua. Aturan lengkapnya di 5.4.

5. Ikon animasi memakai **SVG + CSS `@keyframes`** di widget, **SVG Lucide +
   Emotion** di Mini App, dan **TGS milik Telegram** di tombol chat. Pustaka
   Lottie tidak muat di widget (46 KB lawan 4 KB) sehingga tidak dipakai di
   sana. Rincian di 7.2.1.

---

## 1. Skill yang dipakai

### 1.1 Routing skill

| Skill | Dipakai untuk | Sifat |
| --- | --- | --- |
| `telegram-bot-ux` | Hierarki menu, alur per layar, copywriting, matriks review klien | Wajib |
| `telegram-bot-keyboards-ui` | Skema callback, jumlah kolom tombol, validator ukuran, helper paginasi | Wajib |
| `emotion-ui-ux` | Styling dan animasi pada kode UI yang kita tulis (widget, Mini App) | Wajib (AGENTS.md) |
| `web-design-guidelines` | Audit aksesibilitas dan konsistensi Mini App | Audit |
| `find-skills` | Mencari skill komunitas untuk Telegram Mini App / tombol | Sudah dijalankan |

Catatan penting: pada pesan chat biasa kita **tidak menulis CSS sama sekali**.
Telegram yang merender. Jadi kewajiban Emotion baru berlaku saat kita menulis
widget atau Mini App.

### 1.2 Hasil `find-skills`

Pencarian dijalankan lewat Skills CLI untuk kata kunci `telegram`,
`telegram mini app`, dan `telegram bot buttons keyboard`.

| Kandidat | Pemasangan | Penilaian |
| --- | --- | --- |
| `sickn33/agentic-awesome-skills@telegram-mini-app` | 1,9K | Opsional, isinya kumpulan aggregator |
| `hlibsuslov/telegram-bot-ui` | 31 bintang | Terlalu kecil, tidak dipakai |
| `claude-office-skills/skills` | 626 bintang, commit terakhir Jan 2026 | Usang |
| `davila7/claude-code-templates` | 35K bintang | Path skill tidak terverifikasi |
| `ssheleg/telegram-dev` | — | Repo 404, jangan dipasang |

Kesimpulan: **dua skill lokal sudah cukup**. Tidak perlu memasang skill baru.

### 1.3 Celah yang harus ditutup manual

`telegram-bot-ux` dan `telegram-bot-keyboards-ui` sama-sama merujuk
`telegram-bot-accessibility` dan `telegram-bot-payments-stars`. Keduanya tidak
ada di repo ini. Karena itu aksesibilitas dan alur pembayaran dikerjakan dengan
checklist manual pada bab 5.2 dan 13.

---

## 2. Kondisi UI saat ini (terukur)

### 2.1 Struktur

| Item | Nilai |
| --- | --- |
| Berkas utama | `modules/telegram_store/bot.py` |
| Panjang | ±1.870 baris |
| Klien API | `urllib` mentah ke Bot API, tanpa framework |
| Titik markup keyboard | 16 |
| Literal `inline_keyboard` | 11 |
| Panggilan `send_message` | 85, sebanyak **67 tanpa `reply_markup`** |
| Pemakaian `style` tombol | **0** |
| Perintah terdaftar | `start`, `produk`, `tambahsaldo` |
| Berkas test | 59 |
| Metode test | 592 (`def test_`) |
| Katalog tersimpan | 71 produk di `data/products.sqlite3` |
| Data order | 0 order, 1 tiket deposit (simulasi) |

Identitas bot dari `getMe`: `@hn_assistent_bot`, id `8781458914`,
`supports_inline_queries=false`, `has_main_web_app=false`,
`can_read_all_group_messages=false`.

Dua fakta terakhir penting: bot **belum punya Mini App terdaftar**, dan belum
punya inline mode. Jadi seluruh navigasi saat ini bergantung pada callback
tombol dan reply keyboard.

### 2.2 Peta layar

| Layar | Fungsi | Markup | Masalah |
| --- | --- | --- | --- |
| Menu utama | `menu_keyboard` (baris 43) | 2 tombol inline | Tidak ada konteks saldo |
| Dashboard | `send_start_dashboard` (baris 772) | angka 1–10 + 2 tombol | Hanya 10 produk |
| Daftar produk | `/produk` (baris 1120) | **reply keyboard** angka 1–5 | Gaya navigasi berbeda |
| Detail produk | `/pilih` | tombol inline | Tidak ada review |
| Tambah saldo | nominal, bank, tiket | inline + reply campur | Banyak langkah tanpa progress |
| Sukses tiket | `deposit_success_keyboard` | inline | Dead end di beberapa jalur |

### 2.3 Delapan cacat nyata

1. **Spinner menggantung.** `_handle_callback` (baris 913) menjalankan
   `_handle_text` lebih dulu, baru memanggil `answerCallbackQuery`. Selama
   panggilan provider lambat, tombol terus berputar dan pengguna mengira bot
   macet. Aturan skill: jawab callback dulu, kerja berat sesudahnya.

2. **Banyak pesan tanpa tombol.** Dari 85 panggilan `send_message`, 67 dikirim
   tanpa `reply_markup`. Sebagian memang pesan antara dan wajar tanpa tombol,
   tetapi pesan galat dan pesan akhir alur ikut di dalamnya sehingga pengguna
   harus mengetik `/start` untuk kembali. Angka ini perlu dipilah per layar
   pada Fase A1 sebelum dipangkas.

3. **Tombol tanpa identitas.** `start_dashboard_keyboard` memakai teks `"1"`
   sampai `"10"`. Pengguna harus mencocokkan angka dengan teks di atasnya.
   `style` belum dipakai sama sekali di seluruh `bot.py`, jadi tidak ada aksi
   yang tampil sebagai tombol utama.

4. **Produk ke-11 tidak terjangkau.** Dashboard memakai `list_products(limit=10)`
   padahal katalog berisi 71 produk. Tidak ada paginasi maupun pencarian dari
   dashboard.

5. **Dua gaya navigasi.** `/start` memakai inline keyboard, `/produk` memakai
   reply keyboard yang menetap di kolom input. Pengguna berpindah konteks tanpa
   alasan.

6. **Tidak ada konfirmasi pesanan.** Mengirim nomor tujuan langsung membuat
   pesanan. Salah ketik berarti pesanan salah tanpa tahap review.

7. **Tombol angka bisa menunjuk produk lain.** Indeks diambil dari state yang
   kedaluwarsa 30 menit. Menekan tombol lama di riwayat chat bisa memilih produk
   yang berbeda dari yang tertulis di layar.

8. **Dua angka rupiah dalam satu baris.** Kode sudah benar hanya mengirim
   `sale_price` (`format_product_list` baris 86, `format_start_dashboard` baris
   111), tetapi banyak nama produk sudah memuat nominal, misalnya `PLN 20.000`.
   Hasil tampilannya:

   ```
   1. PLN 20.000
      Rp 23.598
   ```

   Pembeli melihat dua angka dan mengira ada dua harga. Dari 71 produk, 40
   nama berakhiran nominal seperti ini. Ini cacat tampilan, bukan cacat
   perhitungan: angka yang dipotong tetap `sale_price`.

---

## 3. Batas platform (dasar seluruh rencana)

### 3.1 Tombol chat

| Kemampuan | Status | Catatan |
| --- | --- | --- |
| Warna tombol | Sebagian | Hanya `primary`, `success`, `danger` |
| Warna bebas / RGB | Tidak | Tidak ada CSS |
| Ikon animasi di tombol | Terbatas | `icon_custom_emoji_id`, perlu entitlement |
| Hover / focus | Tidak | Telegram yang merender |
| Ukuran font, sudut, bayangan | Tidak | Tidak bisa diatur |
| Animasi kustom | Tidak | Hanya efek bawaan aplikasi |

Ikon custom emoji adalah berkas TGS (Lottie) yang diputar Telegram. Untuk
memakainya pada tombol, bot harus memiliki username Fragment atau pemilik bot
berstatus Premium. **Status ini belum diverifikasi untuk bot ini**, jadi Fase B
dianggap opsional sampai dicek.

### 3.2 Widget di dalam bubble

Bot API yang dipakai sebagai acuan: **10.5 (22 Nov 2026)**. Endpoint widget dan
rich message sudah hidup di server Telegram — diuji memakai token bot ini dan
keduanya membalas `chat not found` untuk `chat_id: 0`, artinya endpoint ada dan
token diterima, bukan 404.

| Batas | Nilai |
| --- | --- |
| Ukuran HTML | 32.768 byte |
| Ukuran setelah zlib level 9 | **4.096 byte** |
| Ukuran state | 1.024 byte per state |
| Panjang request | 1–64 byte |
| Panjang jawaban | 1.024 byte |
| Timeout | 15 detik |
| Rate limit | 5 request / 5 detik per pengguna, 1 permintaan berjalan |
| Sandbox | QuickJS, tanpa jaringan, tanpa iframe |
| Input | pointer dan click saja; tanpa keyboard |
| Animasi | transisi, `@keyframes`, `requestAnimationFrame` |
| Aksesibilitas | `prefers-reduced-motion` dihormati |
| Distribusi | chat pribadi dengan bot (produksi) |

Widget adalah satu-satunya cara menaruh animasi CSS di dalam pesan chat.

### 3.3 Mini App

Mini App berjalan di WebView penuh: CSS, JS, gambar, animasi vektor, haptic
feedback, dan Bottom Button. Tidak ada batas 4 KB. Syaratnya: domain HTTPS
publik, validasi `initData`, dan pendaftaran di BotFather. Bot ini belum punya
keduanya.

### 3.4 Hitungan Emotion (blocker Fase B)

| Berkas | Ukuran mentah | zlib level 9 |
| --- | --- | --- |
| `public/vendor/emotion-css.umd.min.js` | 15.374 byte | **6.202 byte** |
| Batas widget | 32.768 byte | **4.096 byte** |

Emotion saja sudah melewati batas terkompresi sebelum satu baris UI ditulis.
Karena AGENTS.md mewajibkan Emotion dan melarang framework styling lain tanpa
keputusan baru, ada tiga pilihan:

| Opsi | Konsekuensi |
| --- | --- |
| A. Widget pakai CSS tulisan tangan | Menyimpang dari standar Emotion, butuh persetujuan |
| B. Lewati widget, langsung Mini App | Standar Emotion utuh, butuh domain HTTPS |
| C. Batalkan animasi di chat | Tidak memenuhi permintaan ikon bergerak |

**Rekomendasi: B untuk animasi penuh, A hanya untuk prototipe satu layar.**

---

## 4. Arsitektur target

```mermaid
flowchart TD
    U[Pengguna Telegram] --> C[Chat: pesan + tombol inline]
    C --> H[bot.py: router callback]
    H --> V[ui/: builder markup murni]
    H --> S[service: katalog, order, saldo]
    C --> W[Widget: 4 KB, animasi CSS terbatas]
    W --> H
    C --> M[Mini App: Vue 3 + TS + Emotion]
    M --> A[API initData tervalidasi]
    A --> S
    V --> S
```

Modul baru, semuanya tanpa efek samping jaringan supaya mudah diuji:

| Path | Isi |
| --- | --- |
| `modules/telegram_store/ui/__init__.py` | Ekspor builder |
| `modules/telegram_store/ui/labels.py` | Konstanta label dan ikon |
| `modules/telegram_store/ui/callback.py` | Encode/decode skema v2 + cek 64 byte |
| `modules/telegram_store/ui/catalog_view.py` | Paginasi dan ringkasan produk |
| `modules/telegram_store/ui/status.py` | Pesan loading, galat, dan pemulihan |
| `modules/telegram_store/miniapp/` | Vue 3 + TS + Vite + Emotion |

`bot.py` tetap menjadi router. Semua pembentukan teks dan tombol dipindah ke
`ui/` agar bisa diuji tanpa jaringan.

---

## 5. Sistem visual

### 5.1 Token

| Token | Nilai | Alasan |
| --- | --- | --- |
| Aksi utama | `style: primary` | Satu aksi utama per layar |
| Aksi menguntungkan | `style: success` | Konfirmasi bayar / berhasil |
| Aksi merusak | `style: danger` | Batalkan pesanan |
| Lebar tombol | 1 tombol per baris untuk aksi utama | Mudah ditekan di layar sempit |
| Tombol sekunder | 2 per baris | Hemat ruang |
| Panjang label | ≤ 24 karakter | Tidak terpotong di Android |
| Nada copy | Kalimat perintah, tanpa singkatan | Konsisten dengan bot lain |
| Angka uang | `Rp 20.000` | Titik ribuan, tanpa desimal |
| Jumlah harga per produk | **1**, harga jual | Hindari dua angka rupiah bersaing |

### 5.2 Warna bukan satu-satunya penanda

Karena `style` hanya tiga nilai dan sebagian klien lama mengabaikannya, setiap
status wajib punya penanda teks:

| Status | Warna | Penanda teks |
| --- | --- | --- |
| Sukses | success | `✅ Berhasil` |
| Gagal | danger | `❌ Gagal` |
| Menunggu | primary | `⏳ Diproses` |
| Peringatan | — | `⚠️ Periksa lagi` |

Ini menutup celah skill aksesibilitas yang tidak tersedia di repo.

### 5.3 Spesifikasi gerak

Video acuan `public/ssstik.io_1793164540873.mp4` (2:43, 576×1024, 30 fps)
dipakai sebagai acuan tempo: masuk cepat, jeda singkat, umpan balik tekan
langsung terasa. Nilai berikut adalah terjemahannya ke parameter yang bisa
dipakai di widget dan Mini App.

| Kejadian | Durasi | Easing | Catatan |
| --- | --- | --- | --- |
| Umpan balik tekan | 120 ms | ease-out | skala 0.97 lalu kembali |
| Elemen masuk | 220 ms | `cubic-bezier(0.2, 0.8, 0.2, 1)` | geser 6 px + pudar |
| Muncul berurutan | jeda 40 ms | sama | maksimal 5 item |
| Perpindahan halaman | 240 ms | sama | geser horizontal |
| Sukses | 320 ms | ease-out | ikon centang tumbuh |
| Mode hemat gerak | 0 ms | — | tanpa transform, hanya opacity |

Aturan tambahan: tidak ada animasi yang menggeser tata letak setelah data
datang; satu animasi per interaksi; tidak ada animasi berulang tanpa henti
kecuali indikator loading yang memang berputar.

### 5.4 Satu harga jual per produk

Dua angka rupiah untuk satu produk membingungkan pembeli: mana yang akan
dipotong. Karena itu ditetapkan satu kontrak tampilan.

**Aturan**

1. Angka rupiah yang tampil hanya `sale_price` (harga jual). Harga modal,
   PPN, dan markup tidak pernah ditampilkan.
2. Nominal di dalam nama produk adalah bagian nama, bukan harga. Ditulis
   ringkas dengan akhiran `K` atau `JT`, tanpa titik ribuan, supaya tidak
   terbaca sebagai rupiah. Contoh: `PLN 20.000` menjadi `PLN 20K`.
3. Satu layar hanya menampilkan satu harga per produk. Tidak ada
   "harga coret", "harga sebelum PPN", atau "harga setelah diskon" berdampingan.
4. Saldo tidak ditampilkan di sebelah harga pada layar detail. Saldo hanya
   muncul sebagai peringatan bila tidak cukup.
5. Label tombol memuat nama ringkas saja; harga hidup di teks pesan, sekali
   per produk, di baris yang sama dengan nomornya.

**Dasar pengukuran dari 71 produk nyata**

| Temuan | Angka |
| --- | --- |
| Nama yang berakhiran nominal bertitik | 40 dari 71 |
| Nama yang sudah memuat teks `Rp` | 0 |
| Label bentrok bila nominal dipangkas mentah | 11 (Axis, DANA, OVO, Indosat, …) |
| Label unik setelah nominal ditulis `K`/`JT` | **71 dari 71** |
| Panjang label setelah dipadatkan | rata-rata 20, maksimum 52 karakter |
| `nama · Rp harga` yang muat 24 karakter | 27 dari 71 |

Angka terakhir yang menentukan bentuk tombol. Kalau harga dipaksa masuk label,
44 dari 71 tombol akan terpotong. Jadi tombol memuat nama saja, dan harga
ditaruh di badan pesan.

**Kenapa nominal nama bukan harga**

`PLN 20.000` punya `price` 21.260. Harga jual dengan PPN 11% menjadi
Rp 23.598, dan dengan markup 10% menjadi Rp 25.958. Menampilkan "20.000" di
samping "Rp 25.958" membuat pembeli mengira ada dua harga yang berbeda untuk
barang yang sama.

---

## 6. Rancangan per layar

### 6.1 Dashboard `/start`

```
🏪 Toko Digital
Saldo: Rp 120.000

Pilih cepat:
1. PLN 20K — Rp 23.598
2. PLN 50K — Rp 57.442
3. Telkomsel 10K — Rp 12.013

[ Lihat semua produk (71) ]
[ Tambah Saldo ]
[ Riwayat Pesanan ]
```

| Tombol | Peran | Gaya |
| --- | --- | --- |
| Nama ringkas produk 1–3 | Aksi utama | primary |
| Lihat semua produk | Navigasi | default |
| Tambah Saldo | Navigasi | default |
| Riwayat Pesanan | Navigasi | default |

Perubahan kunci: tombol membawa nama produk, bukan angka telanjang. Indeks
tetap dipakai di callback, tetapi selalu disertai nomor versi katalog. Tombol
hanya memuat nama ringkas (`PLN 20K`) karena `nama · Rp harga` tidak muat di
sebagian besar tombol; harga tampil sekali di badan pesan.

### 6.2 Daftar produk `/produk`

- Satu gaya navigasi saja: inline keyboard. Reply keyboard dihapus.
- 8 produk per halaman, tiap baris `nomor. Nama ringkas — Rp harga jual`.
- Tombol per produk memuat nama ringkas saja, tanpa angka rupiah.
- Baris navigasi: `‹ Sebelumnya`, `1/9`, `Berikutnya ›`.
- Tombol `Cari` memakai `switch_inline_query_current_chat` bila inline mode
  diaktifkan; sebelum itu, tombol mengirim petunjuk format `/produk kata`.

### 6.3 Detail produk

```
PLN Prabayar 20K
SKU: pln20
Harga jual: Rp 23.598

[ Beli sekarang ]
[ Kembali ke daftar ]
```

Hanya satu angka rupiah di layar ini. SKU tetap tampil sebagai identitas,
bukan harga. Saldo tidak dicantumkan; kalau tidak cukup, barulah muncul
peringatan beserta selisihnya. `Beli sekarang` hanya membuka layar review,
tidak memotong saldo.

### 6.4 Review dan konfirmasi

```
Konfirmasi pesanan
Produk: PLN 20K
Nomor tujuan: 1234 5678 9012
Total: Rp 23.598

[ ✅ Bayar sekarang ]
[ ✏️ Ubah nomor ]
[ ❌ Batalkan ]
```

Ini menutup cacat nomor 6. Nomor tujuan ditampilkan berkelompok agar salah
ketik terlihat. `Total` sama persis dengan `Harga jual` di layar sebelumnya,
supaya tidak ada angka yang berubah di menit terakhir.

### 6.5 Status pesanan

| Tahap | Teks | Tombol |
| --- | --- | --- |
| Diterima | `⏳ Pesanan diterima` | `Batalkan` (danger, hanya < 30 detik) |
| Diproses | `⏳ Sedang diproses` | `Segarkan` |
| Sukses | `✅ Berhasil` + nomor transaksi | `Beli lagi`, `Menu` |
| Gagal | `❌ Gagal: alasan` | `Coba lagi`, `Hubungi admin`, `Menu` |

Tidak ada layar tanpa tombol keluar.

### 6.6 Tambah saldo

Empat langkah dengan indikator posisi di judul: `Tambah Saldo (2/4)`.
Nominal memakai tombol cepat plus opsi isi manual. Setelah bukti transfer
diunggah, bot membalas tiket dengan nomor tiket dan tombol `Salin nomor tiket`.

### 6.7 Galat dan pemulihan

Semua pesan galat memakai pola: apa yang gagal, apa yang harus dilakukan, satu
tombol pulih, satu tombol menu. Contoh:

```
❌ Produk gagal dimuat
Koneksi ke penyedia sedang lambat.

[ Coba lagi ]
[ Menu utama ]
```

---

## 7. Spesifikasi payload

### 7.1 Skema callback v2

Batas keras Telegram: 64 byte. Skema harus bisa membedakan katalog yang berubah.

| Aksi | Contoh | Byte |
| --- | --- | --- |
| Pindah halaman | `v1:page:3` | 9 |
| Pilih item | `v1:item:42` | 10 |
| Konfirmasi | `v1:confirm:42` | 13 |
| Batalkan | `v1:cancel:42` | 12 |
| Nominal cepat | `v1:amount:500000` | 16 |

Aturan:

1. Semua callback diawali versi. Callback tanpa versi dianggap menu lama dan
   dijawab dengan pesan "menu sudah diperbarui" plus dashboard baru — perilaku
   ini sudah ada di `_refresh_stale_menu` dan dipertahankan.
2. ID item adalah indeks di dalam snapshot katalog tersimpan, bukan indeks di
   teks pesan. Snapshot disimpan per chat dengan `catalog_version`.
3. Callback tidak berisi harga. Harga selalu dibaca ulang dari penyimpanan saat
   konfirmasi.
4. Validator menolak callback di atas 64 byte sebelum dikirim.

### 7.2 Ikon

| Lapis | Ikon | Syarat |
| --- | --- | --- |
| Chat, tanpa entitlement | Emoji statis di teks | Selalu bisa |
| Chat, dengan entitlement | `icon_custom_emoji_id` (TGS milik Telegram) | Username Fragment / Premium |
| Widget | SVG inline + CSS `@keyframes` | Muat 4 KB terkompresi |
| Mini App | SVG animasi, lalu Lottie bila perlu | Tanpa batas 4 KB |

Ikon custom emoji harus diinventaris lebih dulu: kirim pesan uji dari akun
pemilik, ambil `custom_emoji_id` dari update, simpan di `labels.py`. Tidak ada
cara menebak ID.

### 7.2.1 Pustaka ikon animasi: apa yang muat di mana

Tidak ada satu pustaka yang bisa dipakai di ketiga lapis, karena batas
ukurannya berbeda jauh.

| Lapis | Yang bergerak | Pustaka | Batas |
| --- | --- | --- | --- |
| Tombol chat | TGS (Lottie) milik Telegram | tidak ada, hanya ID | 1 ikon per tombol |
| Widget, ikon bergerak | SVG + CSS `@keyframes` | **tidak ada pustaka** | 4.096 byte total |
| Widget, ikon diam | SVG Lucide disalin inline | tidak ada, berkas statis | ±500 byte per ikon |
| Mini App | SVG beranimasi | `lucide-vue-next` + `@emotion/css` | bundle web |
| Mini App | animasi vektor kompleks | `vue3-lottie` / `dotlottie-vue` | bundle web |

#### Kenapa widget tidak boleh memakai pustaka

Diukur di mesin ini dengan zlib level 9, satuan byte:

| Kandidat | Mentah | Terkompresi | Muat 4.096? |
| --- | --- | --- | --- |
| `emotion-css.umd.min.js` | 15.374 | 6.202 | Tidak |
| `lottie_light.min.js` 5.12.2 | 168.236 | 46.374 | Tidak |
| `lottie.min.js` 5.12.2 | 305.543 | 76.050 | Tidak |
| Satu ikon Lucide (SVG) | 459–815 | ±250 | Ya |

Player Lottie terkecil masih 46 KB terkompresi, sebelas kali batas widget.
Animasi di widget karena itu ditulis tangan sebagai SVG + CSS. Saya sudah
menguji satu layar utuh berisi header berikon berputar, tiga kartu produk, dan
tiga ikon beranimasi: **3.169 byte mentah, 1.552 byte terkompresi**. Masih
seperempat dari batas.

Efek yang bisa dibuat tanpa pustaka: ikon berputar (`rotate`), garis menggambar
diri (`stroke-dasharray` + `stroke-dashoffset`), denyut (`scale` + `opacity`),
centang tumbuh, transisi halaman (`translateX`), dan umpan balik tekan
`scale(.97)` selama 120 ms. Semuanya dimatikan oleh
`prefers-reduced-motion: reduce`.

#### Pustaka untuk Mini App

| Pustaka | Versi | Lisensi | Dipakai untuk |
| --- | --- | --- | --- |
| `lucide-vue-next` | 1.0.0 | ISC | ikon dasar, tree-shakeable |
| `@emotion/css` | sesuai repo | MIT | styling + `keyframes` |
| `vue3-lottie` | 4.0.0 | MIT | membungkus `lottie-web` |
| `@lottiefiles/dotlottie-vue` | 0.13.4 | MIT | memutar `.lottie`, lebih ringan |
| `@phosphor-icons/vue` | 2.2.1 | MIT | cadangan bila Lucide kurang |
| `@rive-app/canvas` | 2.61.0 | MIT | **tidak dipakai**, berlebihan |

Ikon Lucide sendiri statis. Yang membuatnya bergerak adalah CSS Emotion di
sekitarnya. Rekomendasi: SVG + Emotion untuk semua ikon antarmuka, Lottie
hanya untuk ilustrasi yang tidak bisa dibuat dengan SVG.

#### Sepuluh ikon dan gerakannya

Nama mengikuti Lucide. Animasi ditulis dengan Emotion `css` + `keyframes` di
Mini App, dan CSS sejenis di widget.

| Aksi | Ikon | Gerak | Pemicu |
| --- | --- | --- | --- |
| Menu utama | `house` | garis menggambar diri | layar dibuka |
| Katalog | `shopping-bag` | angkat 2 px | tekan |
| Saldo | `wallet` | denyut halus | saldo berubah |
| Tambah saldo | `plus` | putar 90° sekali | tekan |
| Riwayat | `receipt-text` | masuk dari kanan | pindah layar |
| Cari | `search` | skala 1.1 | fokus input |
| Kembali | `chevron-left` | geser 3 px | tekan |
| Berhasil | `circle-check` | tumbuh 0.6 → 1, 320 ms | sukses |
| Gagal | `circle-alert` | goyang 2° tiga kali | gagal |
| Memuat | `loader-circle` | putar terus | selama request |

Untuk produk, ikon mengikuti kategori: `zap` untuk PLN, `smartphone` untuk
pulsa dan data, `signal` untuk paket internet. Ketiganya diberi animasi
berbeda supaya kartu tidak terasa seragam: kilat menggambar diri, ponsel
berdenyut sekali saat dipilih, batang sinyal menyala berurutan.

#### Tombol chat: satu-satunya jalur animasi

Tanpa entitlement, ikon di tombol chat hanya emoji statis. Dengan entitlement,
`icon_custom_emoji_id` memutar TGS.

Set custom emoji sendiri **bisa dibuat**. `createNewStickerSet` menerima
`sticker_type: "custom_emoji"`, dengan nama set berakhiran
`_by_<bot_username>` dan 1–50 sticker awal. Berkasnya TGS hasil ekspor
Bodymovin-TG dari After Effects, dengan aturan: kanvas 512×512, maksimal 3
detik, 60 fps, di bawah 64 KB, harus loop.

Yang tetap terkunci adalah **penampilannya**: tombol hanya merender custom
emoji bila bot punya username Fragment atau pemilik bot berstatus Premium.
Jadi membuat aset bisa dilakukan sekarang; menampilkannya di tombol tetap
menunggu salah satu syarat itu.

Kesimpulan: kalau tujuannya "ikon bergerak", widget dan Mini App adalah
jawabannya. Tombol chat hanya bisa menampilkan ikon bergerak milik Telegram.

### 7.3 Validator

`telegram-bot-keyboards-ui` menyediakan `scripts/validate_keyboard.py`. Validator
dijalankan sebagai test unit atas setiap builder di `ui/`, sehingga tombol
kembar, label kosong, dan callback kepanjangan gagal sebelum dikirim ke Telegram.

---

## 8. Rencana TDD

Setiap fase menulis test yang gagal lebih dulu, lalu implementasi terkecil.

### Fase A — chat-native

| Test | Perilaku yang dikunci |
| --- | --- |
| `test_callback_dijawab_sebelum_kerja_berat` | `answerCallbackQuery` terkirim sebelum service dipanggil |
| `test_dashboard_memakai_nama_ringkas` | Label tombol memuat nama ringkas, tanpa rupiah |
| `test_satu_harga_jual_per_produk` | Tiap produk hanya punya satu angka rupiah di layar |
| `test_label_menyebut_rupiah_ditolak` | Label tombol yang memuat `Rp` gagal validasi |
| `test_nominal_dalam_nama_diringkas` | `PLN 20.000` menjadi `PLN 20K` |
| `test_nama_bentrok_tetap_unik` | Axis 5K dan Axis 10K tidak menjadi dua tombol `Axis` |
| `test_dashboard_memakai_style_primary` | Tepat satu tombol `primary` per layar |
| `test_daftar_produk_menampilkan_halaman_pertama` | 8 item, navigasi 1/9 |
| `test_halaman_terakhir_tanpa_tombol_berikutnya` | Tidak ada tombol mati |
| `test_produk_tanpa_katalog_tetap_punya_tombol_menu` | Tidak ada dead end |
| `test_callback_tanpa_versi_membuka_dashboard_baru` | Menu lama tidak mengeksekusi aksi |
| `test_callback_kepanjangan_ditolak` | Batas 64 byte |
| `test_review_tidak_memotong_saldo` | Saldo berubah hanya setelah konfirmasi |
| `test_reply_keyboard_tidak_dipakai_lagi` | Satu gaya navigasi |

### Fase B — widget

| Test | Perilaku |
| --- | --- |
| `test_widget_terkompresi_di_bawah_4096` | Gate ukuran |
| `test_widget_hanya_satu_permintaan_berjalan` | Antrean |
| `test_request_widget_maksimal_64_byte` | Kontrak payload |
| `test_widget_tanpa_javascript_tetap_terbaca` | Teks fallback |
| `test_widget_menghormati_reduced_motion` | Animasi mati |
| `test_widget_tanpa_pustaka_eksternal` | Tidak ada `<script src>` maupun CDN |
| `test_ikon_svg_punya_jalur_alternatif` | Ikon tetap bermakna tanpa animasi |

### Fase C — Mini App

| Test | Perilaku |
| --- | --- |
| `test_init_data_kadaluwarsa_ditolak` | Validasi tanda tangan |
| `test_init_data_pengguna_lain_ditolak` | Kepemilikan data |
| `test_tombol_bayar_nonaktif_saat_menunggu` | Spinner + disabled Emotion |
| `test_daftar_produk_71_item_terpaginasi` | Skala katalog |
| `test_setiap_ikon_punya_keyframes_emotion` | Tidak ada CSS global manual |
| `test_animasi_mati_di_reduced_motion` | Semua keyframes dibungkus media query |
| `test_lottie_hanya_dimuat_saat_dibutuhkan` | Tidak masuk bundle awal |

---

## 9. Rancangan widget

Satu layar: pemilih produk tiga item, dengan transisi masuk dan umpan balik
tekan. Tujuannya membuktikan bahwa animasi di dalam bubble layak dilanjutkan.

| Bagian | Isi |
| --- | --- |
| Ukuran target | < 3.500 byte terkompresi (menyisakan ruang state) |
| State | `{ "page": 0, "picked": null }` |
| Request | `{"a":"p","i":3}` atau `{"a":"pick","i":42}` yaitu 16–26 byte |
| Jawaban | `{ items: [...], page: 1, of: 9 }` di bawah 1.024 byte |
| Gagal | Tampilkan pesan dan tombol `Coba lagi` |
| Batas | Tanpa gambar eksternal, tanpa font eksternal |

Bila opsi A (CSS tulisan tangan) tidak disetujui, fase ini dilewati dan
langsung ke Fase C.

---

## 10. Rancangan Mini App

Stack: Vue 3 + TypeScript + Vite, styling dan animasi dengan Emotion
(`@emotion/css`), karena Emotion di React tidak berlaku di Vue. Halaman: katalog,
detail, checkout, status, saldo.

| Aspek | Keputusan |
| --- | --- |
| Animasi ikon | SVG animasi atau Lottie buatan sendiri |
| Umpan balik tekan | 120 ms skala, haptic bila tersedia |
| Tombol kirim | `disabled` + spinner selama request |
| Mode gelap | Ikuti `themeParams` Telegram |
| Safe area | Hormati `viewportHeight` dan inset |
| Fallback | Tombol "Buka di chat" bila WebView gagal |

Syarat sebelum mulai: domain HTTPS, endpoint validasi `initData`, dan
pendaftaran Mini App di BotFather (`has_main_web_app` saat ini `false`).

---

## 11. Urutan kerja dan perkiraan

| Fase | Isi | Perkiraan |
| --- | --- | --- |
| 0 | Inventaris ikon, cek entitlement, snapshot payload lama | 2 jam |
| A1 | Callback dijawab lebih dulu, dead end dihapus | 2 jam |
| A2 | Dashboard dan daftar produk baru, paginasi, nama ringkas satu harga | 7 jam |
| A2b | Uji 71 produk nyata: tidak ada label bentrok, tidak ada rupiah ganda | 1 jam |
| A3 | Review, konfirmasi, status pesanan | 5 jam |
| A4 | Tambah saldo empat langkah | 4 jam |
| B | Prototipe widget + gate ukuran | 12 jam |
| C | Mini App Vue 3 + TS | 40 jam |
| QA | Matriks klien dan mode gelap | 8 jam |

Fase A bisa dikirim sendiri tanpa menunggu keputusan apa pun.

---

## 12. Risiko

| Risiko | Dampak | Mitigasi |
| --- | --- | --- |
| Emotion tidak muat di widget | Fase B terhenti | Keputusan pemilik repo, atau lewati ke Mini App |
| Entitlement custom emoji tidak ada | Ikon tombol statis | Emoji teks sebagai fallback permanen |
| Widget belum tersedia di semua klien | Layar kosong | Fallback ke pesan teks biasa |
| 592 test lama bergantung pada label angka | Perubahan meluas | Ubah test per layar, satu commit per topik |
| Reply keyboard masih dipakai kode lain | Navigasi ganda | Hapus setelah paginasi stabil |
| Domain HTTPS belum ada | Mini App tidak bisa | Siapkan subdomain sebelum Fase C |

---

## 13. Kriteria penerimaan

1. Semua layar punya tombol keluar atau kembali.
2. Tidak ada tombol dengan teks angka saja.
3. Callback dijawab dalam 1 detik sejak ditekan.
4. Seluruh 71 produk terjangkau lewat paginasi.
5. Pesanan selalu melewati layar review.
6. Setiap status punya penanda teks selain warna.
7. Diuji pada Android, iOS, Desktop, dan Web Telegram; mode terang dan gelap;
   serta `prefers-reduced-motion` aktif.
8. Menu lama di riwayat chat tidak pernah mengeksekusi aksi.
9. Setiap produk hanya menampilkan **satu** angka rupiah, yaitu harga jual.
   Tidak ada nominal nama yang terbaca sebagai harga kedua.

---

## 14. Keputusan yang menunggu pemilik repo

1. **Widget:** boleh memakai CSS tulisan tangan karena Emotion melebihi 4 KB,
   atau lewati widget dan langsung Mini App?
2. **Ikon:** apakah bot punya username Fragment atau pemilik berstatus Premium
   untuk `icon_custom_emoji_id`?
3. **Hosting:** apakah ada domain HTTPS yang bisa dipakai untuk Mini App?
4. **Cakupan rilis:** Fase A saja lebih dulu, atau langsung menyiapkan C?

---

## 15. Status implementasi (22 Des 2026)

Bagian ini mencatat apa yang sudah masuk ke `modules/telegram_store/bot.py`
beserta tes yang menguncinya. Rencana di atas tetap menjadi acuan; bila ada
perbedaan kecil antara sketsa dan kode, kode di bagian ini yang berlaku.

### 15.1 Yang sudah jalan

| Fase | Perilaku | Tes |
| --- | --- | --- |
| A1 | Semua callback dijawab lebih dulu; layar galat punya `Coba Lagi` dan `Menu Utama`; alasan provider di-escape | `test_ui_fase_a1_tdd.py` |
| A2 | Nama produk diringkas (`20.000` → `20K`, `1.000.000` → `1JT`), label maksimal 24 karakter dan unik di satu layar; hanya satu harga jual per produk | `test_satu_harga_tdd.py` |
| A2b | Katalog 71 produk dibagi 8 per halaman, nomor urut global, tombol `‹ Sebelumnya` / `› Berikutnya`, dashboard hanya 3 produk | `test_product_pagination_tdd.py`, `test_ui_dashboard_nav_tdd.py` |
| A3 | Kirim nomor tujuan membuka **review** (`Konfirmasi pesanan`); saldo baru terpotong setelah `✅ Bayar sekarang`. Tombol `✏️ Ubah nomor` mengembalikan produk pada halaman katalog asalnya, `❌ Batalkan` kembali ke dashboard | `test_fase_a3_review_tdd.py` |
| A3 | Layar status memakai tahap `⏳ Pesanan diterima`, `⏳ Sedang diproses`, `✅ Berhasil`, `❌ Gagal: alasan`; tombol menyesuaikan tahap (`Segarkan status`, `Beli lagi`, `Coba lagi`, `Hubungi admin`, `Menu Utama`) | `test_fase_a3_status_screen_tdd.py` |
| A4 | Tambah Saldo bernomor: `Tambah Saldo (2/4)` → `Pilih Bank` `Langkah 3 dari 4` → nama pemilik `Langkah 4 dari 4` → tiket `Langkah 4 dari 4` | `test_fase_a4_deposit_steps_tdd.py` |

Suite modul Telegram Store: **632 tes, semua lulus** (5 skip). Perintah:

```
python -m unittest discover -s modules/telegram_store/tests -t .
```

### 15.2 Keputusan teknis yang diambil

1. **State review disimpan per chat** di `_pending_orders` dan ikut
   dipersistensi ke `bot_states` dengan kunci `pending:<chat_id>`, jadi review
   tetap bisa dibayar setelah bot restart (TTL state tetap berlaku).
2. **Anti tap ganda** memakai dua lapis: entri `_pending_orders` dihapus
   sebelum provider dipanggil, lalu dedupe order 5 menit di
   `TelegramStoreService._recent_duplicate`. Tap kedua menampilkan pesan
   "tidak ada pesanan menunggu konfirmasi" tanpa transaksi baru.
3. **Validasi nomor tetap di layar review**: nomor yang tidak lolos
   `validate_customer_no` berhenti sebelum review, produk tetap terpilih, dan
   layar galat menyediakan tombol pulih.
4. **`/beli SKU nomor` tetap satu langkah** untuk kompatibilitas skrip admin
   dan tes lama. Jalur ini bukan jalur pelanggan; tombol pelanggan selalu
   lewat review. Bila nanti ingin `/beli` juga wajib konfirmasi, cukup arahkan
   perintah itu ke `_open_order_review()`.
5. **Hasil pesanan** memakai keyboard `Segarkan status`, `Beli lagi`, dan
   `Menu Utama`. Bila pesan hasil gagal terkirim, produk dikembalikan ke state
   supaya pengguna bisa memesan ulang; dedupe mencegah tagihan ganda.

### 15.3 Yang belum dikerjakan

| Item | Alasan |
| --- | --- |
| Batas 30 detik untuk tombol `Batalkan` di tahap Diterima | Provider belum menyediakan pembatalan; tombol akan menyesatkan |
| `icon_custom_emoji_id` bergerak | Butuh username Fragment/Premium dari pemilik bot |
| Widget inline dan Mini App Vue 3 | Menunggu keputusan domain HTTPS dan cakupan rilis (Fase B/C) |
| Nomor tiket `Salin nomor tiket` | Perlu tombol `copy_text`, hanya tersedia di Bot API terbaru |
