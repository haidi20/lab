---
name: gitpush
description: Lakukan git pull dari branch aktif lalu git push dengan commit message Bahasa Indonesia yang menjelaskan perubahan secara lengkap. Gunakan skill ini saat user meminta $gitpush atau minta push perubahan ke remote.
---

# gitpush

Workflow dua langkah: pull dulu untuk sinkronisasi, lalu commit dan push dengan pesan yang informatif.

## Langkah 1 — Git Pull

Jalankan pull dari branch yang sedang aktif:

```bash
git pull origin <branch-aktif>
```

- Deteksi branch aktif dengan `git branch --show-current`.
- Jika terjadi merge conflict, hentikan dan laporkan conflict ke user. Jangan lanjut ke push.
- Jika sudah up-to-date, tetap lanjut ke langkah 2.

## Langkah 2 — Analisis Perubahan

Sebelum menulis pesan commit, jalankan:

```bash
git diff --staged
git diff
git status
```

Pahami apa yang berubah: file apa, fungsi apa, tujuannya apa.

## Langkah 3 — Commit dan Push

Tulis pesan commit dalam **Bahasa Indonesia**, mengikuti format konvensional:

```
<type>: <ringkasan singkat dalam Bahasa Indonesia>

- <perubahan spesifik 1>
- <perubahan spesifik 2>
- <perubahan spesifik 3>
```

**Type yang valid:** `feat`, `fix`, `test`, `refactor`, `docs`, `chore`, `style`

**Aturan pesan:**
- Baris pertama: maksimal 72 karakter, ringkas tapi jelas
- Body: bullet poin per perubahan, spesifik (sebutkan nama file/fungsi/fitur)
- Gunakan Bahasa Indonesia natural, bukan terjemahan kaku
- Jangan tulis pesan generik seperti "update kode" atau "perbaikan"

**Contoh pesan yang benar:**
```
test: tambah test SPA branch store dan PDF export kasir

- Tambah ProductSpaBranchStoreTest untuk multi-product, empty array, invalid branch, dan DataTable filter
- Tambah ProductFnbBranchStoreTest dengan coverage yang sama untuk FNB
- Tambah CashierSalesPdfExportTest untuk validasi angka transaction, discount, netto di PDF personal dan group
- Tambah E2E spec spa-finance-create-branch untuk login finance dan submit produk ke cabang pilihan
```

Jalankan:
```bash
git add -A
git commit -m "<pesan>"
git push origin <branch-aktif>
```

- Push ke branch yang sama dengan branch aktif, **bukan** ke main/master kecuali user eksplisit meminta.
- Jangan gunakan `--force` kecuali user minta.
- Laporkan hasil push (branch, commit hash, ringkasan) ke user setelah selesai.
