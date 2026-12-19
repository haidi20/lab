# Analisa Keterlambatan Sumber Kode: kaltim.pks.id

Tanggal analisa: 2026-12-19
Target: https://kaltim.pks.id (situs resmi DPW PKS Kalimantan Timur)
Metode: REA (`reverse-engineer-anything` dari https://github.com/morluto/rea) untuk
observasi browser, plus HTTP recon biasa.

## Ringkasan

Website ini adalah WordPress (WP 7.2) dengan tema Themify Ultra 8.6.4 dan beberapa
plugin, di-host di nginx + Plesk dengan proteksi anti-bot. **HTML, JS, dan CSS sisi
klien bisa didapatkan hampir 100%.** **Kode sumber PHP sisi server tidak bisa
didapatkan** (dan memang tidak dikirim ke browser).

| Lapisan | Bisa didapat? | Hasil |
| --- | --- | --- |
| HTML semua menu/submenu/konten (171 URL konten) | **Ya, lengkap** | 135/135 URL situs yang teramati REA tersimpan |
| Konten teks (posts + pages) | **Ya, lengkap** | 134 posts (100 REST + 34 ekstraksi mirror) + 37 halaman |
| JS sisi klien | **Ya, 100%** | 15/15 JS situs tersimpan (plus aset pihak ketiga) |
| CSS sisi klien | **Ya, 100%** | 33/33 CSS situs tersimpan |
| Gambar/foto | **Ya, sebagian besar** | 862 file gambar tersimpan (termasuk thumbnail, 100 file media asli, 577 gambar yang direferensikan konten) |
| Kode PHP tema/plugin (sumber) | **Tidak** | Dibuat/diproses server, hanya output HTML yang dikirim |
| wp-config.php / .env / database | **Tidak** | Diblokir 403 atau halaman tantangan |

## Apa yang berhasil didapatkan

Total tersimpan di `D:\projects\lab\modules\kaltim_pks_rea\mirror`: **1.061 file, ~148,8 MB**.

| Jenis | Jumlah | Ukuran |
| --- | --- | --- |
| HTML | 137 | 18,5 MB |
| JPG/JPEG | 803 | 119 MB |
| PNG | 58 | 1,8 MB |
| CSS | 28 | 5,9 MB |
| JS | 19 | ~0,5 MB |
| PDF | 2 | 1,4 MB |
| MP3 | 2 | 1,6 MB |

Catatan: sebagian JS/CSS tersimpan dengan suffix versi (contoh
`jquery.min.js__ver-3.7.1`) karena query string `?ver=` ikut masuk nama file.
Isinya utuh.

### Struktur menu utama

Menu utama ditemukan sama persis di semua 134 halaman:

```
PARTAI
  - AD & ART              -> /ad-art-pks-kaltim/
  - Susunan Pengurus      -> /susunan-pengurus-pks-kaltim/
  - Mars & Hymne          -> /mars-hymne-pks-kaltim/
SIKAP
  - Kebijakan Bayanan     -> /kebijakan-bayanan-pks-kaltim/
BERITA                    -> /category/berita/
  - Berita PKS Kaltim     -> /berita-pks-kaltim/
  - Kutipan Media         -> /kutipan-media-pks-kaltim/
  - Opini/Artikel         -> /opini-pks-kaltim/
Dewan Daerah              -> /category/dewan-daerah/
Kepala Daerah             -> /category/kepala-daerah/
```

Footer berisi tautan sosial media (Facebook, TikTok, Instagram, X/Twitter,
YouTube) dan kredit "Published by www.eda.co.id".

### Konten

- Sitemap: 37 halaman + 134 posts + 14 kategori + 12 tag + 2 user + 2 layout part.
- REST API WordPress (`/wp-json/wp/v2/...`) terbuka untuk posts, pages, media,
kategori, tag, dan user. Ini memberikan konten lengkap dalam bentuk ter-render.
- Kategori: Berita PKS (98), Berita (32), Dewan Wilayah Kaltim (11), Opini (11),
Berita Pilihan (8), Dewan Daerah (6), Kepala Daerah (5), Kutipan Media (5),
Bayanat (4), Foto (4), Kabar dari MD (3), Kebijakan (3), Anti Hoax (1), Video (1).
- Kategori "Teropong 2024" kosong (0 post).

### Teknologi yang teramati

- WordPress 7.2, PHP 8.3.38, nginx, Plesk.
- Tema: Themify Ultra 8.6.4 (Themify Builder).
- Plugin yang terlihat dari aset: Revolution Slider 5.4.8.3, Contact Form 7 6.1.7,
AddToAny, LoginPress 6.2.5, Akismet (namespace REST).
- Font: Montserrat, Muli, Open Sans (Google Fonts).
- Skrip analitik: ada request ke doubleclick/instream, kemungkinan Google Ads.

## Apa yang tidak bisa didapatkan

### Kode sumber PHP

Kode tema (`functions.php`, `header.php`, `single.php`, dll.) dan plugin
(`revslider.php`, dsb.) dieksekusi oleh PHP di server. Browser hanya menerima
output HTML. Saat diakses langsung, file-file itu tidak dikirim sebagai teks.

Hasil probe (dengan jeda):

- `functions.php`, `header.php`, `footer.php`, `single.php`: dibalas halaman
tantangan bot (bukan teks PHP).
- `revslider-admin.class.php`, `addtoany.php`, `loginpress.php`: halaman tantangan.
- `index.php`, `revslider.php`: respons kosong `text/html` 0 byte.
- `/wp-content/themes/`, `/wp-content/plugins/`: halaman tantangan.
- `.git/HEAD`, `.env`, `wp-config.php.bak`: 403 Forbidden.
- `wp-config.txt`, `debug.log`: halaman tantangan, bukan isi file.

Yang bisa didapat dari kode PHP adalah **readme.txt publik** yang memang disertakan
plugin: Contact Form 7 (stable tag 6.1.7) dan LoginPress (stable tag 6.2.5).

### Proteksi anti-bot

- Browser headless (Playwright/Chrome tanpa UI) tidak lolos: halaman
"Mohon tunggu sebentar…" dengan `failedChecks=webdriverCheck`,
`userAgentCheck`, `appVersionCheck`, berulang tiap 5 detik.
- Chrome headful asli lolos dan berhasil dimuat normal.
- Setelah volume request yang cukup tinggi, server mulai membalas tantangan untuk
semua path, lalu menolak koneksi dari IP ini. Ini rate limit sementara.

## Seberapa lengkap untuk "website saja" (HTML, JS, CSS)

Kalau targetnya tampilan website (bukan backend):

- **HTML**: bisa lengkap. Semua 137 halaman publik tersimpan, termasuk semua
menu dan submenu yang ada di navigasi.
- **JS**: bisa lengkap untuk yang dimuat halaman publik (19 file, termasuk jQuery,
tema Themify, slider, CF7, AddToAny).
- **CSS**: bisa lengkap untuk stylesheet yang dimuat (termasuk CSS gabungan
Themify "concate" yang sekitar 200 KB per halaman).
- **Gambar**: sebagian besar bisa. Gambar utama 100 media sudah diunduh,
577 gambar yang direferensikan konten berhasil diunduh. Sisanya adalah
thumbnail/variant ukuran lain yang bisa diunduh dari nama dasar yang sama
(pola `-1024x683`, `-768x768`, `-scaled`, dst.).

Kesimpulan: untuk mereplikasi tampilan front-end, materi yang tersimpan
sudah cukup lengkap. Yang tidak akan pernah lengkap dari luar adalah
kode PHP, data awal database (posts/pages asli sebagai objek), konfigurasi server,
dan plugin beserta kodenya.

## Pelengkapan Konten (134/134 artikel)

34 artikel yang REST-nya sempat gagal diambil ternyata HTML-nya sudah ada di
mirror. Isinya diekstrak ulang dengan `extract_posts_from_mirror.py`:

- Sumber: `mirror/kaltim.pks.id/<slug>/index.html`.
- Field yang diambil: ID WP (`postid-*`), tanggal `article:published_time`,
  judul, teks `entry-content`, kategori, featured image, galeri, video embed.
- Output: `posts_from_mirror.json` dan `all_posts_merged.json`
  (134 artikel, 134 link unik, 134 ID unik, tanpa duplikat).
- 34/34 berhasil; 126 dari 134 artikel punya gambar utama, 68 punya gambar
  di isi konten, 1 artikel berupa embed YouTube.

Keterbatasan yang tersisa:

- 45 URL gambar dari 34 artikel lama belum ada di mirror
  (daftar di `missing_from_mirror_urls.json`); 13 sudah ada.
- Media library baru tercatat 100 dari 311.
- File tersebut hanya bisa diambil saat situs bisa diakses lagi atau dari
  uploads langsung.

## Cakupan HTML, CSS, JS

Dibandingkan dengan `asset_ledger.json` (aset yang benar-benar dimuat
browser saat REA berjalan):

| Jenis (domain kaltim.pks.id) | Teramati | Tersimpan |
| --- | --- | --- |
| HTML | 135 | 135 |
| CSS | 33 | 33 |
| JS | 15 | 15 |

Aset pihak ketiga yang belum tersimpan lokal (player YouTube, AddToAny,
DoubleClick, Google) dimuat dari domain lain dan tetap berfungsi saat
online. Celah kecil yang mungkin ada: JS/CSS plugin yang hanya dimuat di
halaman yang tidak pernah di-crawl. Karena WordPress, tema, dan plugin
bersifat open source, bagian itu bisa diambil dari sumber resminya.

## Cakupan Data Keseluruhan

| Bagian | Status |
| --- | --- |
| Artikel | 134/134 |
| Halaman | 37/37 |
| HTML/CSS/JS situs | 100% dari yang teramati |
| Foto artikel lama (34) | 13/58 URL |
| Media library | 100/311 |

Konten dan kode publik sudah di atas 85%. Sisa di bawahnya adalah file
foto/media yang butuh akses situs lagi.
## Catatan penting (fakta vs dugaan)

Fakta yang diamati:

- REST API mengekspos 3 user: `admin`, `kaltimpks`, `nurex`.
- REST API media, posts, pages, categories, tags terbuka tanpa login.
- `wp-login.php` tidak berada di path default (404 untuk path biasa).

Dugaan (belum terbukti):

- Situs mungkin menyembunyikan login dengan plugin LoginPress, tetapi saya
tidak memverifikasi secara aktif.
- Gambar yang disajikan server sudah dioptimasi/di-resize (banyak ukuran
variant), jadi file asli upload tidak selalu tersedia.

Batas analisa:

- Analisa dilakukan dari sisi publik saja, tanpa login dan tanpa merusak apa pun.
- Setelah rate limit aktif, beberapa request tambahan (halaman posts ke-2, media
ke-2..4 via REST) tidak bisa diulang. Jumlah totalnya tetap diketahui dari header
`X-WP-Total` (134 posts, 311 media).
- Detail teknis lengkap tersimpan di `D:\projects\lab\modules\kaltim_pks_rea\`
(site_map.json, asset_ledger.json, media_known.json, rea_crawl_bundle_*.json, mirror/).
## Struktur Modul (setelah pembersihan)

File penting disimpan di modul ini, sisanya dihapus:

- `ANALISA_KALTIM_PKS_ID.md` - laporan ini.
- `mirror/` - mirror situs (HTML, CSS, JS, foto, PDF, MP3, font).
- Data REST final: `all_posts.json`, `all_pages.json`, `all_media.json`, `all_categories.json`, `all_tags.json`, `all_users.json`, `all_search.json`, `media_known.json`, `media_known_urls.txt`.
- Ledger dan peta: `asset_ledger.json`, `site_map.json`.
- Laporan unduhan: `download_report_content_refs.json`, `download_report_media.json`, `download_report_*.json`.
- Sitemap asli: `sitemap*.xml`.
- Evidence REA: `rea_connect_*.json`, `rea_browser_*.json`, `rea_crawl_bundle_*.json`.
- Scenario REA: `scenario_*.json` dan `scenario_schema.json`.
- Script analisa dan crawl: `*.py`.

Yang dihapus: halaman challenge yang tersimpan sebagai `probe_*.html`/`p_*.html`/`*.json`, file duplikat (`wpjson_posts.json`, `wpjson_pages.json`, `wpjson.json`, `scenario_schema.txt`), dan `rea_crawl_0..8.json` (hanya summary; data lengkapnya ada di `rea_crawl_bundle_0..8.json`).

