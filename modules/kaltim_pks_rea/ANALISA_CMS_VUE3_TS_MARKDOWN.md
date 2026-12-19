# Analisa Mendalam: CMS Vue 3 + TypeScript dengan Page/Artikel Berbasis Markdown (Fitur seperti WordPress)

Tanggal: 2026-12-19
Konteks: user meminta analisa mendalam memakai `$find-skills` untuk membangun fitur "buat page dan artikel yang support tulis di .md" dengan Vue 3 + TypeScript dan fitur yang mirip WordPress.

---

## 1. Ringkasan Eksekutif

Membangun CMS seperti WordPress dengan Vue 3 + TypeScript dan konten Markdown sangat mungkin dilakukan. Bagian frontend (editor, preview, manajemen halaman/artikel) adalah bagian yang paling matang di ekosistem Vue. Bagian yang perlu perhatian serius justru backend, autentikasi, penyimpanan media, versioning (revisi), dan keamanan rendering Markdown.

Kesimpulan singkat:

- Layak dan realistis untuk dibangun bertahap.
- Markdown adalah format penyimpanan yang bagus untuk konten artikel/page, dengan catatan frontmatter wajib divalidasi (misalnya dengan Zod).
- Fitur inti WordPress bisa ditiru 1:1 secara konsep; fitur seperti plugin ecosystem dan theme marketplace tidak perlu ditiru.
- Estimasi MVP (CRUD page + artikel Markdown, media, draft/publish) sekitar 2-4 minggu kerja satu developer berpengalaman; paritas fitur WordPress inti sekitar 2-3 bulan.

---

## 2. Hasil `$find-skills`

Pencarian dijalankan dengan `npx skills find` untuk query `vue`, `markdown`, dan `typescript`. Hasil paling relevan beserta penilaian kualitasnya:

### Vue 3

| Skill | Installs | Sumber | Penilaian |
| --- | --- | --- | --- |
| `vuejs-ai/skills@vue-best-practices` | 48.8K | `vuejs-ai` | Sangat relevan, sumber resmi-ish, rekomendasi utama |
| `vuejs-ai/skills@vue-debug-guides` | 30.1K | `vuejs-ai` | Berguna saat debugging |
| `vuejs-ai/skills@vue-pinia-best-practices` | 20.2K | `vuejs-ai` | Relevan untuk state management CMS |
| `vuejs-ai/skills@vue-router-best-practices` | 18.4K | `vuejs-ai` | Relevan untuk routing admin/public |
| `vuejs-ai/skills@vue-testing-best-practices` | 17K | `vuejs-ai` | Relevan untuk TDD (sesuai AGENTS.md repo ini) |
| `vuejs-ai/skills@create-adaptable-composable` | 16.5K | `vuejs-ai` | Berguna untuk composable editor/autosave |
| `unovue/shadcn-vue@shadcn-vue` | 6.9K | `unovue` | Opsional untuk komponen UI |

### Markdown

| Skill | Installs | Sumber | Penilaian |
| --- | --- | --- | --- |
| `obsidianmd/obsidian-skills@obsidian-markdown` | 106.5K | `obsidianmd` | Sangat relevan, sumber resmi Obsidian |
| `github/awesome-copilot@markdown-to-html` | 10K | `github` | Berguna untuk pipeline render |
| `assistant-ui/skills@markdown` | 5K | `assistant-ui` | Relevan untuk rendering Markdown di UI |
| `jimliu/baoyu-skills@baoyu-format-markdown` | 29.3K | `jimliu` | Opsional untuk formatting |

### TypeScript

| Skill | Installs | Sumber | Penilaian |
| --- | --- | --- | --- |
| `wshobson/agents@typescript-advanced-types` | 109.4K | `wshobson` | Relevan untuk tipe konten/frontmatter |
| `backnotprop/pstack@typescript-best-practices` | 22.8K | `backnotprop` | Relevan |
| `cursor/plugins@typescript-best-practices` | 16.3K | `cursor` | Relevan, sumber resmi Cursor |

### Instalasi yang direkomendasikan

```bash
npx skills add vuejs-ai/skills@vue-best-practices -g -y
npx skills add vuejs-ai/skills@vue-pinia-best-practices -g -y
npx skills add vuejs-ai/skills@vue-router-best-practices -g -y
npx skills add vuejs-ai/skills@vue-testing-best-practices -g -y
npx skills add obsidianmd/obsidian-skills@obsidian-markdown -g -y
npx skills add wshobson/agents@typescript-advanced-types -g -y
```

Catatan: `npx skills find` hanya menampilkan sampel acak dari ekosistem, jadi masih bisa ada skill lain yang lebih spesifik (misalnya khusus TipTap atau CodeMirror).

---

## 3. Target Fitur (Paritas WordPress Inti)

### 3.1 Konten

- Artikel (post) dan halaman (page) sebagai dua tipe konten.
- Draft, pending review, published, scheduled, private, trash.
- Slug otomatis dan bisa diedit manual.
- Excerpt/ringkasan, featured image.
- Kategori dan tag untuk artikel.
- Parent/child untuk halaman (hierarki).
- Revisi otomatis dan riwayat versi.
- Autosave, preview sebelum publish.
- Jadwal publish.

### 3.2 Media

- Upload gambar, file, PDF.
- Media library dengan pencarian dan filter.
- Ukuran otomatis (thumbnail, medium, large) atau minimal satu versi.
- Alt text dan caption.
- Penyimpanan lokal atau object storage (S3-compatible).

### 3.3 Pengguna dan Hak Akses

- Login/logout, session.
- Peran: admin, editor, author, contributor (mirip WordPress).
- Pembatasan aksi per peran.

### 3.4 Pengaturan Situs

- Nama situs, tagline, URL, logo.
- Menu navigasi.
- Permalink pattern.
- SEO dasar dan sitemap.
- Homepage bisa menampilkan artikel terbaru atau halaman statis.

### 3.5 Publik

- Halaman daftar artikel dengan paginasi.
- Halaman detail artikel/page.
- Arsip kategori/tag.
- Pencarian.
- RSS.
- Sitemap.

### 3.6 Yang sengaja tidak ditiru

- Marketplace plugin/theme.
- Multi-site.
- Editor block Gutenberg (bisa diganti Markdown).
- Komentar pihak ketiga (opsional, bisa ditambah nanti).

---

## 4. Arsitektur yang Direkomendasikan

### 4.1 Stack

| Lapisan | Pilihan | Alasan |
| --- | --- | --- |
| Frontend | Vue 3 + TypeScript + Vite | Ekosistem Vue kuat, dev experience cepat |
| Routing | Vue Router 4 | Standar untuk SPA admin + publik |
| State | Pinia | State editor, auth, dan daftar konten |
| Editor | CodeMirror 6 atau Milkdown | CodeMirror untuk Markdown mentah + preview; Milkdown untuk WYSIWYG Markdown |
| Render Markdown | `markdown-it` + `DOMPurify`, atau `unified` (`remark-parse` → `remark-gfm` → `remark-rehype` → `rehype-sanitize` → `rehype-highlight`) | Pipeline `unified` lebih fleksibel dan aman |
| Validasi | Zod | Frontmatter dan payload API |
| Backend | Node.js + Hono/Fastify + TypeScript | Satu bahasa dengan frontend |
| Database | SQLite (dev) / PostgreSQL (prod) + Drizzle ORM | Skema jelas, migrasi mudah |
| Media | Filesystem lokal atau S3-compatible | Fleksibel |
| Auth | Session cookie httpOnly + Argon2id | Sederhana dan aman |
| Test | Vitest + Playwright | Sesuai AGENTS.md repo |

### 4.2 Alternatif cepat (lebih sedikit kode sendiri)

- Nuxt 3 + Content module: Markdown jadi sumber konten, tapi kurang cocok untuk CRUD dari UI admin.
- Supabase (Postgres + Auth + Storage): mempercepat backend, tetap Vue 3 di frontend.
- Directus/Strapi sebagai headless CMS: dapat fitur WordPress-like hampir gratis, frontend Vue hanya konsumen API. Pilihan ini paling cepat jika tujuannya "punya CMS sekarang", bukan "membangun CMS".

---

## 5. Desain Markdown sebagai Sumber Konten

### 5.1 Format file

```md
---
title: "Contoh Artikel"
slug: contoh-artikel
type: post
status: published
date: 2026-12-19T09:00:00+08:00
categories: [politik]
tags: [kaltim, pemilu]
excerpt: "Ringkasan singkat."
featured_image: /media/2026/12/contoh.jpg
author: haidi
---

Isi artikel dalam Markdown…
```

### 5.2 Aturan penting

- Frontmatter divalidasi Zod sebelum disimpan; tolak YAML yang tidak sesuai skema.
- Body disimpan apa adanya (source of truth), HTML hasil render dibuat saat baca atau di-cache.
- Sanitasi wajib di sisi server saat render, jangan hanya di client.
- Larang HTML mentah di Markdown kecuali diizinkan eksplisit.
- URL gambar relatif diselesaikan ke media library.
- Simpan hash konten untuk mendeteksi perubahan dan menghindari revisi duplikat.

### 5.3 Kapan Markdown kurang cocok

- Layout kompleks seperti landing page dengan grid/column (WordPress block editor lebih cocok).
- Konten yang butuh shortcode/komponen interaktif. Solusi: dukung subset direktif atau MDX secara terbatas.

---

## 6. Skema Data

```ts
type PostStatus = 'draft' | 'pending' | 'published' | 'scheduled' | 'private' | 'trash';
type PostType = 'post' | 'page';

interface Content {
  id: string;
  type: PostType;
  title: string;
  slug: string;
  status: PostStatus;
  bodyMd: string;
  excerpt: string | null;
  featuredMediaId: string | null;
  parentId: string | null;       // untuk page
  authorId: string;
  publishedAt: string | null;
  createdAt: string;
  updatedAt: string;
  deletedAt: string | null;
}

interface Revision {
  id: string;
  contentId: string;
  bodyMd: string;
  title: string;
  authorId: string;
  createdAt: string;
}

interface Term {
  id: string;
  taxonomy: 'category' | 'tag';
  name: string;
  slug: string;
}

interface Media {
  id: string;
  filename: string;
  mime: string;
  size: number;
  url: string;
  alt: string | null;
  width: number | null;
  height: number | null;
  uploadedBy: string;
  createdAt: string;
}

interface User {
  id: string;
  username: string;
  email: string;
  passwordHash: string;
  role: 'admin' | 'editor' | 'author' | 'contributor';
}
```

Tabel relasi: `content_terms(content_id, term_id)`, `content_revisions`, `media`, `users`, `sessions`, `settings`.

---

## 7. API

Desain REST sederhana, bisa juga meniru bentuk `/wp-json/wp/v2/` jika ingin kompatibel dengan tooling WordPress.

```text
POST   /api/auth/login
POST   /api/auth/logout
GET    /api/me

GET    /api/contents?type=post&status=draft&page=1
POST   /api/contents
GET    /api/contents/:id
PATCH  /api/contents/:id
DELETE /api/contents/:id          (soft delete -> trash)
POST   /api/contents/:id/publish
POST   /api/contents/:id/revisions
GET    /api/contents/:id/revisions

GET    /api/terms?taxonomy=category
POST   /api/terms

POST   /api/media                  (multipart upload)
GET    /api/media
DELETE /api/media/:id

GET    /api/public/posts
GET    /api/public/posts/:slug
GET    /api/public/pages/:slug
GET    /api/public/search?q=...
```

Aturan: validasi input dengan Zod, otorisasi per peran di setiap endpoint, rate limit pada login dan upload.

---

## 8. Struktur Frontend Vue 3

```text
src/
  app/
    router.ts
    stores/
      auth.ts
      editor.ts
      contents.ts
  features/
    contents/
      components/ContentList.vue
      components/ContentForm.vue
      components/MarkdownEditor.vue
      components/MarkdownPreview.vue
      composables/useAutosave.ts
      composables/useMarkdown.ts
      api.ts
      types.ts
    media/
    terms/
    settings/
  pages/
    admin/...
    public/...
  shared/
    components/
    lib/
```

Prinsip: satu fitur satu folder, tipe bersama di `shared`, akses API terpusat di `api.ts` per fitur.

### 8.1 Editor Markdown

- Mode split: editor kiri, preview kanan (opsional toggle).
- Toolbar: bold, italic, heading, link, image, code, table.
- Shortcut keyboard.
- Autosave debounce 1-2 detik dengan indikator status.
- Upload gambar drag-and-drop yang menyisipkan `![alt](/media/...)`.
- Word/character count.
- Tampilan error frontmatter yang jelas.

### 8.2 Preview dan render

- Render memakai pipeline yang sama dengan server agar hasil konsisten.
- Sanitasi `rehype-sanitize` dengan skema allowlist.
- Code block dengan highlight.
- Gambar lazy-load dan `alt` wajib.

---

## 9. Keamanan

- XSS: sanitasi Markdown/HTML, larang `javascript:` URL, allowlist tag.
- Upload: validasi MIME dengan magic bytes, batasi ukuran, simpan di luar web root atau beri nama acak.
- Auth: cookie httpOnly + SameSite=Lax/Strict, CSRF token untuk mutasi.
- Password: Argon2id atau bcrypt cost tinggi.
- Otorisasi: cek peran di server, jangan hanya menyembunyikan tombol di UI.
- Rate limit: login, upload, pencarian.
- Revisi: jangan pernah hard delete konten tanpa konfirmasi.
- Backup database dan media.

---

## 10. Testing (TDD)

- Unit: parser frontmatter, sanitasi, slugify, permission matrix.
- Komponen: editor, preview, form validasi dengan Vitest + Vue Test Utils.
- API: CRUD, publish, revisi, upload, otorisasi.
- E2E Playwright: login → buat artikel Markdown → preview → publish → tampil di halaman publik.
- Regresi: konten lama tetap render sama setelah upgrade parser (snapshot).

---

## 11. Roadmap Bertahap

| Fase | Isi | Estimasi |
| --- | --- | --- |
| 0 | Setup Vue 3 + TS + Vite, router, Pinia, lint/test | 1-2 hari |
| 1 | Backend minimal, auth sesi, skema DB | 3-5 hari |
| 2 | CRUD artikel/page + editor Markdown + preview aman | 5-7 hari |
| 3 | Media library + upload gambar di editor | 3-5 hari |
| 4 | Kategori/tag, status, revisi, autosave | 4-6 hari |
| 5 | Halaman publik, pencarian, RSS, sitemap | 4-6 hari |
| 6 | Peran pengguna, pengaturan situs, menu | 3-5 hari |
| 7 | SEO, redirect, hardening, E2E | 3-5 hari |

Total MVP realistis: sekitar 2-4 minggu kerja penuh; paritas fitur inti WordPress 2-3 bulan.

## 12. Risiko dan Mitigasi

| Risiko | Mitigasi |
| --- | --- |
| XSS via Markdown/HTML | Sanitasi server + client, allowlist, test payload |
| Kehilangan konten saat edit | Autosave + revisi + soft delete |
| Editor lambat pada artikel panjang | Debounce, virtualisasi preview, render bertahap |
| Konflik edit dua pengguna | `updatedAt` optimism lock / ETag |
| Upload besar | Batas ukuran, kompresi, object storage |
| Migrasi konten dari WordPress | Impor via REST API WordPress (`/wp-json/wp/v2/posts`) ke Markdown + frontmatter |
| Scope melebar | Fokus paritas inti, tanpa plugin marketplace |

## 13. Rekomendasi Akhir

1. Mulai dari MVP: auth, CRUD artikel/page, editor Markdown, preview aman, media upload, publish.
2. Gunakan Markdown + frontmatter sebagai source of truth, bukan HTML tersimpan.
3. Pasang skill Vue/TypeScript/Markdown yang direkomendasikan di bagian 2 sebelum mulai menulis kode.
4. Ikuti TDD sesuai AGENTS.md repo ini.
5. Jika target utama adalah situs seperti `kaltim.pks.id`, migrasi konten dari REST API WordPress justru relatif mudah karena isi artikel tersedia sebagai HTML; HTML bisa dikonversi ke Markdown dengan `turndown` lalu frontmatter dibangun dari field REST.
