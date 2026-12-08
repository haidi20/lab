# Codex combo `cd` gagal menjalankan terminal: `unsupported call`

**Tanggal:** 8 Desember 2026
**Gejala:** sesi Codex dengan combo `cd` (node Cutad via 9Router) tidak bisa
menjalankan perintah terminal. Setiap percobaan tool call ditolak
`unsupported call` — termasuk `functions`, `functions.exec_command`,
`functions.exec`, `functions.shell`, `functions.terminal`,
`functions.powershell`, `functions.bash`, `collaboration`, dan `clock`.

**Status:** selesai. Perbaikan sudah diterapkan dan diverifikasi end-to-end.
Runbook bila gejala muncul lagi ada di bagian **Jika `unsupported call`
Muncul Lagi**.

## Lokasi File yang Perlu Diperbaiki

| # | File | Peran | Yang dicek/diubah |
|---|---|---|---|
| 1 | `C:\Users\nhaid\.codex\model-catalog.local.json` | Katalog model Codex — **sumber masalah utama** | `models[]` → entri `slug` `cd`/`tipr`/`gabung` → `use_responses_lite` harus `false` |
| 2 | `C:\Users\nhaid\.codex\config.toml` | Config Codex CLI | `model`, `[model_providers.*]`, `wire_api` harus `chat` untuk Cutad |
| 3 | `C:\Users\nhaid\AppData\Roaming\9router\db\data.sqlite` | DB 9Router | tabel `providerNodes` → `cutad` → `apiType` harus `chat` |
| 4 | `E:\apps\nodejs\node_modules\9router\app\.next-cli-build\server\chunks\1297.js` | Translator Responses → Chat 9Router | modul `65377` — tool `namespace` tidak di-flatten (bug permanen) |
| 5 | `E:\apps\nodejs\node_modules\9router\app\.next-cli-build\server\chunks\5330.js` | Jalur Codex di 9Router | modul `4338` — hoisting `additional_tools` hanya aktif untuk model `responsesLite` + `web_search` |
| 6 | `modules/codex_cutad/fix_responses_lite.py` | Skrip perbaikan (repo ini) | cek/perbaiki flag lite + backup otomatis |
| 7 | `modules/codex_cutad/tests/test_fix_responses_lite.py` | Test skrip | 15 test, semua hijau |

Path 9Router mengikuti instalasi npm di mesin ini. Kalau lokasinya beda:

```powershell
(Get-CimInstance Win32_Process -Filter "Name='node.exe'" |
  Where-Object { $_.CommandLine -match '9router' }).CommandLine
```

## Proses Analisa

1. **Pisahkan sisi provider dari sisi harness.**
   Ping langsung ke 9Router (`POST /v1/responses`) dengan definisi tool
   `exec_command`: combo `cd` dan submodelnya (`cd/deepseek-v4-pro`,
   `cd/deepseek-v4.1-flash`, `cd/gpt-6-luna`, `cd/glm-5.3-flash`) semuanya
   membalas `function_call` dengan nama tool benar. Jalur provider sehat.

2. **Reproduksi end-to-end.**
   `codex exec` dengan model `cd` diminta menjalankan `git status`. Model
   melaporkan semua nama tool ditolak `unsupported call`. Diulang dengan
   sandbox longgar — hasil sama, jadi bukan masalah izin.

3. **Bedah rollout log.**
   Model mencoba banyak nama tool dan semuanya ditolak. Model juga mengeluh
   tools tampil sebagai namespace dengan `properties: {}` (skema kosong).

4. **Tangkap request mentah.**
   Proxy pencatat Node.js dipasang di depan 9Router. Hasilnya:
   - request Codex **tidak punya field `tools` di level atas**;
   - definisi tool ada di dalam `input` sebagai
     `{"type":"additional_tools","tools":[{"type":"namespace","name":"functions","tools":[...]}]}`;
   - ini perilaku **Responses "lite"** Codex CLI 0.172.

5. **Telusuri kode 9Router.**
   Translator Responses → Chat di `chunks/1297.js` (modul `65377`) memang
   membaca `ADDITIONAL_TOOLS`, tetapi tidak memecah `namespace`.

## Temuan (Akar Masalah)

- `use_responses_lite: true` pada entri `cd` di katalog Codex membuat Codex
  mengirim tools sebagai item `additional_tools` di dalam `input`, bukan di
  field `tools`.
- Node `cutad` di 9Router memakai `apiType: "chat"`, sehingga request harus
  melewati translator Responses → Chat.
- Translator di `chunks/1297.js` modul `65377` melakukan ini:

  ```js
  } else if (b === g.Du.ADDITIONAL_TOOLS) {
    Array.isArray(a.tools) && m.push(...a.tools);
  }
  ...
  let r = [...Array.isArray(b.tools) ? b.tools : [], ...m];
  return r.length > 0 && (e.tools = r.map(a => {
    if (a.function) return a;
    let b = a.name;              // namespace punya name = "functions"
    if (!b || ...) return null;
    return { type: "function",
             function: { name: b, parameters: i(a.parameters) } };
  }).filter(Boolean));
  ```

  Tool `namespace` tidak di-flatten. Karena namespace hanya punya
  `name: "functions"` tanpa `parameters`, hasilnya satu tool `functions`
  dengan skema `{type:"object",properties:{}}`. `exec_command` dan tool lain
  di dalam `namespace.tools` hilang.
- Jalur hoisting di `chunks/5330.js` (modul `4338`) tidak menolong: hanya
  aktif bila model terdaftar `responsesLite` di daftar `cx` 9Router **dan**
  request memuat `web_search`. Combo `cd` tidak memenuhi itu.
- Model lalu mengarang nama tool (`functions.exec_command`, dst) yang tidak
  terdaftar di harness → `unsupported call`.
- Combo `jero`/`jr/*`/`mr/*` tidak punya entri di katalog Codex, jadi memakai
  default (lite mati) dan `tools` terkirim normal. Itu sebabnya combo lain
  terlihat sehat.

## Perbaikan yang Diterapkan

### Cara cepat (aktif sekarang)

Matikan Responses lite untuk model yang lewat node 9Router `apiType: chat`.

```powershell
cd D:\projects\lab
python -m modules.codex_cutad.fix_responses_lite --cek   # lihat dulu
python -m modules.codex_cutad.fix_responses_lite         # perbaiki + backup
```

Target default: `cd`, `tipr`, `gabung`. Model lain bisa ditambah dengan
`--model <slug>` (boleh berulang).

Setelah itu **restart Codex / buka thread baru**, lalu uji:

```powershell
codex exec -C D:\projects\lab --model cd "jalankan git status"
```

Hasil verifikasi:

| Kondisi | Hasil |
|---|---|
| Sebelum patch | semua tool call `unsupported call`, `git status` tidak jalan |
| Sesudah patch | model memanggil `exec_command`, `git status` jalan dan hasilnya benar |
| `fix_responses_lite --cek` | `Semua model target sudah lite=false.` |

### Cara permanen (belum diterapkan)

Patch translator 9Router di `chunks/1297.js` modul `65377` agar mem-flatten
`namespace` sebelum mapping tool:

```js
r = r.flatMap((tool) =>
  tool?.type === "namespace" && Array.isArray(tool.tools)
    ? tool.tools.map((inner) => ({ ...inner, type: "function" }))
    : [tool]
);
```

Patch ini hilang setiap 9Router di-upgrade, jadi perlu dicatat ulang.

## Jika `unsupported call` Muncul Lagi

Ikuti urutan ini; berhenti begitu penyebabnya ketemu.

### Langkah 1 — Pastikan polanya sama

Semua tool ditolak (`functions`, `functions.exec_command`, `clock`, dst)
berarti kasus ini. Kalau hanya satu nama tool yang ditolak, model memanggil
nama yang salah.

### Langkah 2 — Cek flag katalog (paling sering)

Katalog bisa ditulis ulang saat Codex/9Router update atau restart.

```powershell
cd D:\projects\lab
python -m modules.codex_cutad.fix_responses_lite --cek
```

- Keluar `Masih lite=true: cd` → jalankan tanpa `--cek`, lalu restart Codex.
- Keluar `Semua model target sudah lite=false.` → lanjut Langkah 3.

Kalau skrip melaporkan katalog tidak ditemukan, set path-nya:

```powershell
python -m modules.codex_cutad.fix_responses_lite --path "$env:USERPROFILE\.codex\model-catalog.local.json"
```

### Langkah 3 — Cek `apiType` node 9Router

Simpan skrip ini sebagai `cek_nodes.py`, lalu jalankan:

```python
import os, sqlite3

db = os.path.join(os.environ["APPDATA"], "9router", "db", "data.sqlite")
con = sqlite3.connect("file:" + db.replace("\\", "/") + "?mode=ro", uri=True)
for name, data in con.execute("select name, data from providerNodes"):
    print(name, str(data)[:160])
```

Hasil sehat di mesin ini:

```
cutad {"prefix":"cd","apiType":"chat","baseUrl":"https://ai.cutad.web.id/v1"}
jerouter {"prefix":"jr","apiType":"chat",...}
mori {"prefix":"mr","apiType":"responses",...}
```

Kalau `cutad` kembali `apiType: "responses"`, ubah ke `chat` lewat UI admin
9Router (backup DB ke `%APPDATA%\9router\db\backups\` dulu).

### Langkah 4 — Tangkap request mentah

Kalau Langkah 2 dan 3 bersih, pasang proxy pencatat di depan 9Router dan
arahkan `base_url` Codex ke proxy itu. Yang dicari di body request:

| Temuan di body | Arti | Tindakan |
|---|---|---|
| ada `tools` di level atas, berisi `exec_command` | sehat | masalah di harness, bukan router |
| tool ada di `input[].type == "additional_tools"` | lite masih aktif | ulangi Langkah 2 |
| tool bernama `functions`, `parameters.properties` kosong | namespace tidak di-flatten | patch permanen 9Router |

### Langkah 5 — Bandingkan dengan combo lain

Jalankan perintah yang sama dengan `jero` atau `mr`. Kalau combo lain jalan,
masalahnya spesifik pada entri katalog/`apiType` model yang gagal.

### Pemulihan cepat

```powershell
# 1. matikan lite
python -m modules.codex_cutad.fix_responses_lite

# 2. kalau skrip tidak bisa dipakai, edit manual:
#    di model-catalog.local.json cari "slug": "cd" lalu set
#    "use_responses_lite": false

# 3. restart Codex, lalu uji
codex exec -C D:\projects\lab --model cd "jalankan git status"
```

Kalau katalog rusak (JSON tidak valid), pulihkan backup terbaru:

```powershell
Get-ChildItem "$env:USERPROFILE\.codex\model-catalog.local.json.bak-*" |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1
```

Salin file backup yang terpilih ke
`C:\Users\nhaid\.codex\model-catalog.local.json`, lalu jalankan
`fix_responses_lite --cek`.

## Catatan

- Kasus ini berbeda dari `2026-11-06-upstream-error-glm52.md`
  (`wire_api`/streaming). Kasus `unsupported call` terjadi setelah endpoint
  streaming Cutad berjalan normal.
- Instalasi 9Router di mesin ini berupa build Next.js ter-minify; modul
  `65377`/`4338` adalah nama modul di bundel, bukan file sumber.
