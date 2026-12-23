"""Backup DB MySQL telegram_data ke dump SQL di folder modul ini.

Hasil disimpan sebagai `telegram_data_backup_YYYY-MM-DD.sql` mengikuti
konvensi backup modul uptime_kuma. Koneksi memakai konfigurasi MYSQL_* dari
`.env` yang sama dengan sync (`SyncConfig`).

Pakai:
    python -m modules.telegram_group_reader.backup_db
    python -m modules.telegram_group_reader.backup_db --folder backups
    python -m modules.telegram_group_reader.backup_db --cek
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import sys
from typing import Any

from modules.telegram_group_reader.sync import SyncConfig, load_env_file

# Pola secret yang sering ter-paste di pesan grup. Dump SQL ikut di-commit
# ke repo, jadi nilai secret harus diredaksi sebelum ditulis.
_POLA_SECRET = (
    re.compile(r"sk-[A-Za-z0-9][A-Za-z0-9_-]{14,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"AQ\.[A-Za-z0-9_-]{20,}"),
    re.compile(r"ya29\.[0-9A-Za-z_-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"GOCSPX-[A-Za-z0-9_-]{20,}"),
    re.compile(r"hf_[A-Za-z0-9]{20,}"),
    re.compile(r"glpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"
    ),
)


def folder_tujuan_default() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def nama_dump(waktu: datetime.datetime | None = None) -> str:
    waktu = waktu or datetime.datetime.now()
    return f"telegram_data_backup_{waktu.strftime('%Y-%m-%d')}.sql"


def _kutip(nama: str) -> str:
    return "`" + nama.replace("`", "``") + "`"


def _redaksi_secret(teks: str) -> str:
    for pola in _POLA_SECRET:
        teks = pola.sub("[REDACTED]", teks)
    return teks


def _literal(nilai: Any) -> str:
    if nilai is None:
        return "NULL"
    if isinstance(nilai, bool):
        return "1" if nilai else "0"
    if isinstance(nilai, (int, float)):
        return repr(nilai)
    if isinstance(nilai, bytes):
        return "X'" + nilai.hex() + "'"
    if isinstance(nilai, datetime.datetime):
        return "'" + nilai.strftime("%Y-%m-%d %H:%M:%S") + "'"
    if isinstance(nilai, datetime.date):
        return "'" + nilai.strftime("%Y-%m-%d") + "'"
    teks = _redaksi_secret(str(nilai)).replace("\\", "\\\\").replace("'", "''")
    return f"'{teks}'"


def buat_dump(koneksi: Any, database: str = "telegram_data") -> tuple[str, dict[str, Any]]:
    """Kembalikan (teks SQL, ringkasan) dari koneksi MySQL yang sudah memilih DB."""
    cursor = koneksi.cursor()
    try:
        cursor.execute("SHOW TABLES")
        daftar_tabel = [row[0] for row in cursor.fetchall()]

        baris = [
            f"-- Backup database `{database}`",
            "SET NAMES utf8mb4;",
            "SET FOREIGN_KEY_CHECKS=0;",
            "",
        ]
        ringkasan: dict[str, Any] = {
            "database": database,
            "jumlah_tabel": len(daftar_tabel),
            "jumlah_grup": 0,
            "jumlah_pesan": 0,
        }
        kunci_jumlah = {
            "telegram_groups": "jumlah_grup",
            "telegram_messages": "jumlah_pesan",
        }

        for nama in daftar_tabel:
            cursor.execute(f"SHOW CREATE TABLE {_kutip(nama)}")
            create_sql = cursor.fetchone()[1]
            baris.append(f"-- Tabel {_kutip(nama)}")
            baris.append(f"DROP TABLE IF EXISTS {_kutip(nama)};")
            baris.append(f"{create_sql};")

            cursor.execute(f"SELECT * FROM {_kutip(nama)}")
            kolom = [desc[0] for desc in cursor.description]
            daftar_kolom = ", ".join(_kutip(k) for k in kolom)
            jumlah = 0
            for isi in cursor.fetchall():
                nilai = ", ".join(_literal(v) for v in isi)
                baris.append(
                    f"INSERT INTO {_kutip(nama)} ({daftar_kolom}) VALUES ({nilai});"
                )
                jumlah += 1
            if nama in kunci_jumlah:
                ringkasan[kunci_jumlah[nama]] = jumlah
            baris.append("")

        baris.append("SET FOREIGN_KEY_CHECKS=1;")
        return "\n".join(baris) + "\n", ringkasan
    finally:
        cursor.close()


def jalankan_backup(
    koneksi: Any,
    database: str = "telegram_data",
    folder: str | None = None,
    waktu: datetime.datetime | None = None,
    timpa: bool = False,
) -> dict[str, Any]:
    """Tulis dump SQL ke folder tujuan. Kembalikan ringkasan hasil."""
    folder = folder or folder_tujuan_default()
    tujuan = os.path.join(folder, nama_dump(waktu))

    if os.path.exists(tujuan) and not timpa:
        raise FileExistsError(
            f"Backup hari ini sudah ada: {tujuan}. Pakai --timpa untuk menulis ulang."
        )

    sql, ringkasan = buat_dump(koneksi, database=database)
    os.makedirs(folder, exist_ok=True)
    with open(tujuan, "w", encoding="utf-8", newline="\n") as berkas:
        berkas.write(sql)

    ringkasan.update(path=tujuan, ukuran=os.path.getsize(tujuan))
    return ringkasan


def _koneksi_dari_env() -> Any:
    import pymysql

    load_env_file()
    config = SyncConfig.from_env()
    return pymysql.connect(
        host=config.mysql_host,
        port=config.mysql_port,
        user=config.mysql_user,
        password=config.mysql_password,
        database=config.mysql_database,
        charset="utf8mb4",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backup DB telegram_data ke dump SQL di folder modul."
    )
    parser.add_argument("--folder", default=None, help="Folder tujuan backup")
    parser.add_argument("--timpa", action="store_true", help="Timpa backup hari ini")
    parser.add_argument("--cek", action="store_true", help="Cek isi DB, tanpa menulis")
    args = parser.parse_args(argv)

    load_env_file()
    database = SyncConfig.from_env().mysql_database
    try:
        koneksi = _koneksi_dari_env()
    except Exception as galat:
        print(f"GAGAL: {galat}", file=sys.stderr)
        return 1

    try:
        if args.cek:
            _, ringkasan = buat_dump(koneksi, database=database)
            print(f"Database: {ringkasan['database']}")
            print(f"Tabel   : {ringkasan['jumlah_tabel']}")
            print(f"Grup    : {ringkasan['jumlah_grup']}")
            print(f"Pesan   : {ringkasan['jumlah_pesan']}")
            return 0
        hasil = jalankan_backup(
            koneksi,
            database=database,
            folder=args.folder,
            timpa=args.timpa,
        )
    except Exception as galat:
        print(f"GAGAL: {galat}", file=sys.stderr)
        return 1
    finally:
        koneksi.close()

    print(f"Backup ditulis: {hasil['path']}")
    print(f"Ukuran        : {hasil['ukuran'] / 1024:.1f} KB")
    print(f"Database      : {hasil['database']}")
    print(f"Grup/Pesan    : {hasil['jumlah_grup']}/{hasil['jumlah_pesan']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
