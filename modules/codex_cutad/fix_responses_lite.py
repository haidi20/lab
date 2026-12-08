"""Matikan `use_responses_lite` untuk model yang lewat 9Router apiType chat.

Akar masalah (diverifikasi live 2026-12-08):
- Entri katalog Codex (`~/.codex/model-catalog.local.json`) untuk model
  `cd`, `tipr`, dan `gabung` memakai `use_responses_lite: true`.
- Dalam mode lite, Codex CLI 0.172 mengirim definisi tool bukan di field
  `tools` level atas, melainkan sebagai item `input` bertipe
  `additional_tools` berisi `{"type": "namespace", ...}`.
- Node 9Router untuk ketiga model itu bertipe `apiType: "chat"`
  (translasi Responses -> Chat Completions) dan belum mengenali bentuk
  `additional_tools`/namespace. Model hanya melihat namespace kosong,
  lalu memanggil nama tool karangan (`functions.exec_command`, dst) yang
  tidak terdaftar di harness -> semua ditolak `unsupported call`.

Fix: `use_responses_lite = false` untuk model tersebut.

Pakai:
    python -m modules.codex_cutad.fix_responses_lite            # perbaiki
    python -m modules.codex_cutad.fix_responses_lite --cek      # cek saja
    python -m modules.codex_cutad.fix_responses_lite --model cd --model tipr

Path default bisa dioverride lewat env CODEX_MODEL_CATALOG.
"""
import argparse
import json
import os
import shutil
import sys
import time

TARGET_DEFAULT = ("cd", "tipr", "gabung")
FIELD = "use_responses_lite"


def path_katalog_default():
    return os.environ.get("CODEX_MODEL_CATALOG") or os.path.expanduser(
        os.path.join("~", ".codex", "model-catalog.local.json")
    )


def target_default():
    return TARGET_DEFAULT


def entri_bermasalah(katalog, target):
    """Slug yang ada di katalog dan masih `use_responses_lite: true`."""
    daftar = {model.get("slug") for model in katalog.get("models", [])}
    hasil = []
    for slug in target:
        if slug not in daftar:
            continue
        for model in katalog.get("models", []):
            if model.get("slug") == slug and model.get(FIELD) is True:
                hasil.append(slug)
                break
    return hasil


def matikan_lite(katalog, target):
    """Kembalikan katalog baru dengan flag lite dimatikan pada target."""
    baru = json.loads(json.dumps(katalog))
    target_set = set(target)
    for model in baru.get("models", []):
        if model.get("slug") in target_set and model.get(FIELD) is True:
            model[FIELD] = False
    return baru


def _baca(path):
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Katalog model tidak ditemukan: {path}. "
            "Jalankan Codex sekali agar katalog dibuat, atau set "
            "CODEX_MODEL_CATALOG ke path yang benar."
        )
    with open(path, encoding="utf-8") as berkas:
        isi = berkas.read()
    try:
        return isi, json.loads(isi)
    except json.JSONDecodeError as galat:
        raise ValueError(
            f"Katalog model bukan JSON valid ({path}): {galat}. "
            "Pulihkan dari file .bak terakhir."
        ) from galat


def terapkan(path, target, cek_saja=False):
    """Cek/perbaiki katalog. Kembalikan ringkasan yang bisa dicetak."""
    isi_lama, katalog = _baca(path)
    perlu = entri_bermasalah(katalog, target)

    if cek_saja or not perlu:
        return {
            "path": path,
            "perlu_diperbaiki": perlu,
            "diubah": [],
            "backup": None,
        }

    backup = f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(path, backup)
    with open(path, "w", encoding="utf-8") as berkas:
        json.dump(matikan_lite(katalog, target), berkas, indent=2)
        berkas.write("\n")

    return {
        "path": path,
        "perlu_diperbaiki": perlu,
        "diubah": perlu,
        "backup": backup,
        "panjang_sebelum": len(isi_lama),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Matikan use_responses_lite untuk model 9Router apiType chat."
    )
    parser.add_argument("--cek", action="store_true", help="Hanya cek, tanpa menulis")
    parser.add_argument("--path", default=None, help="Path katalog model")
    parser.add_argument(
        "--model",
        action="append",
        dest="model",
        help="Slug model yang diperbaiki (boleh berulang)",
    )
    args = parser.parse_args(argv)

    path = args.path or path_katalog_default()
    target = tuple(args.model) if args.model else target_default()

    try:
        ringkasan = terapkan(path, target, cek_saja=args.cek)
    except (FileNotFoundError, ValueError) as galat:
        print(f"GAGAL: {galat}", file=sys.stderr)
        return 1

    print(f"Katalog: {ringkasan['path']}")
    print(f"Model dicek: {', '.join(target)}")
    if ringkasan["perlu_diperbaiki"]:
        print(f"Masih lite=true: {', '.join(ringkasan['perlu_diperbaiki'])}")
    else:
        print("Semua model target sudah lite=false.")
    if ringkasan["diubah"]:
        print(f"Diperbaiki: {', '.join(ringkasan['diubah'])}")
        print(f"Backup: {ringkasan['backup']}")
        print("Restart Codex/sesi agar katalog baru terbaca.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
