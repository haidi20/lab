"""Backup DB live Uptime Kuma ke dump SQL di folder modul ini.

Server Uptime Kuma (`http://localhost:3001/dashboard`) memakai DB di
`D:\\learns\\uptime-kuma\\data\\kuma.db` dengan mode WAL. Backup dilakukan
lewat koneksi SQLite read-only supaya isi WAL ikut terbaca dan file live
tidak terganggu.

Hasil disimpan sebagai `uptime_kuma_backup_YYYY-MM-DD.sql` mengikuti
konvensi backup yang sudah ada di modul ini.

Pakai:
    python -m modules.uptime_kuma.backup_db
    python -m modules.uptime_kuma.backup_db --sumber D:\\learns\\uptime-kuma\\data\\kuma.db
    python -m modules.uptime_kuma.backup_db --cek

Sumber bisa dioverride lewat env KUMA_DB atau KUMA_DATA_DIR.
"""
import argparse
import datetime
import os
import sqlite3
import sys

SUMBER_DEFAULT = r"D:\learns\uptime-kuma\data\kuma.db"


def sumber_default():
    return (
        os.environ.get("KUMA_DB")
        or (os.path.join(os.environ["KUMA_DATA_DIR"], "kuma.db")
            if os.environ.get("KUMA_DATA_DIR")
            else SUMBER_DEFAULT)
    )


def folder_tujuan_default():
    return os.path.dirname(os.path.abspath(__file__))


def nama_dump(waktu=None):
    waktu = waktu or datetime.datetime.now()
    return f"uptime_kuma_backup_{waktu.strftime('%Y-%m-%d')}.sql"


def _buka_readonly(path):
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"DB Uptime Kuma tidak ditemukan: {path}. "
            "Pastikan server berjalan atau set KUMA_DB ke path yang benar."
        )
    uri = "file:" + path.replace("\\", "/") + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True)
        con.execute("PRAGMA query_only = ON")
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.DatabaseError as galat:
        raise ValueError(
            f"File bukan database SQLite yang valid ({path}): {galat}"
        ) from galat
    return con


def _kutip(nama):
    return "[" + nama.replace("]", "]]") + "]"


def buat_dump(path):
    """Kembalikan (teks SQL, ringkasan) dari DB pada path."""
    con = _buka_readonly(path)
    try:
        integritas = con.execute("PRAGMA quick_check").fetchone()[0]
        objek = con.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
            "ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 "
            "WHEN 'view' THEN 2 ELSE 3 END, rowid"
        ).fetchall()

        baris = ["PRAGMA foreign_keys=OFF;", "BEGIN TRANSACTION;"]
        jumlah_tabel = 0
        for tipe, nama, sql in objek:
            if tipe == "table":
                jumlah_tabel += 1
            baris.append(f"{sql.strip()};")
            if tipe != "table":
                continue
            kolom = [
                info[1]
                for info in con.execute(f"PRAGMA table_info({_kutip(nama)})")
            ]
            daftar_kolom = ", ".join(_kutip(k) for k in kolom)
            for isi in con.execute(f"SELECT * FROM {_kutip(nama)}"):
                nilai = ", ".join(_literal(v) for v in isi)
                baris.append(
                    f"INSERT INTO {_kutip(nama)} ({daftar_kolom}) VALUES ({nilai});"
                )
        baris.append("COMMIT;")

        ringkasan = {
            "sumber": path,
            "integritas": integritas,
            "jumlah_tabel": jumlah_tabel,
        }
        for tabel, kunci in (
            ("monitor", "jumlah_monitor"),
            ("user", "jumlah_user"),
            ("heartbeat", "jumlah_heartbeat"),
        ):
            try:
                ringkasan[kunci] = con.execute(
                    f"SELECT count(*) FROM {_kutip(tabel)}"
                ).fetchone()[0]
            except sqlite3.DatabaseError:
                ringkasan[kunci] = None
        return "\n".join(baris) + "\n", ringkasan
    finally:
        con.close()


def _literal(nilai):
    if nilai is None:
        return "NULL"
    if isinstance(nilai, bool):
        return "1" if nilai else "0"
    if isinstance(nilai, (int, float)):
        return repr(nilai)
    if isinstance(nilai, bytes):
        return "X'" + nilai.hex() + "'"
    teks = str(nilai).replace("'", "''")
    return f"'{teks}'"


def jalankan_backup(sumber=None, folder=None, waktu=None, timpa=False):
    """Tulis dump SQL. Kembalikan ringkasan hasil."""
    sumber = sumber or sumber_default()
    folder = folder or folder_tujuan_default()
    tujuan = os.path.join(folder, nama_dump(waktu))

    if os.path.exists(tujuan) and not timpa:
        raise FileExistsError(
            f"Backup hari ini sudah ada: {tujuan}. "
            "Pakai --timpa untuk menulis ulang."
        )

    sql, ringkasan = buat_dump(sumber)
    os.makedirs(folder, exist_ok=True)
    with open(tujuan, "w", encoding="utf-8", newline="\n") as berkas:
        berkas.write(sql)

    ringkasan.update(
        path=tujuan,
        ukuran=os.path.getsize(tujuan),
    )
    return ringkasan


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Backup DB Uptime Kuma ke dump SQL di folder modul."
    )
    parser.add_argument("--sumber", default=None, help="Path kuma.db live")
    parser.add_argument("--folder", default=None, help="Folder tujuan backup")
    parser.add_argument("--timpa", action="store_true", help="Timpa backup hari ini")
    parser.add_argument("--cek", action="store_true", help="Cek sumber, tanpa menulis")
    args = parser.parse_args(argv)

    sumber = args.sumber or sumber_default()
    try:
        if args.cek:
            _, ringkasan = buat_dump(sumber)
            print(f"Sumber   : {ringkasan['sumber']}")
            print(f"Integritas: {ringkasan['integritas']}")
            print(f"Tabel    : {ringkasan['jumlah_tabel']}")
            print(f"Monitor  : {ringkasan['jumlah_monitor']}")
            print(f"User     : {ringkasan['jumlah_user']}")
            print(f"Heartbeat: {ringkasan['jumlah_heartbeat']}")
            return 0
        hasil = jalankan_backup(
            sumber=sumber, folder=args.folder, timpa=args.timpa
        )
    except (FileNotFoundError, ValueError, FileExistsError) as galat:
        print(f"GAGAL: {galat}", file=sys.stderr)
        return 1

    print(f"Backup ditulis: {hasil['path']}")
    print(f"Ukuran        : {hasil['ukuran'] / 1024:.1f} KB")
    print(f"Integritas    : {hasil['integritas']}")
    print(f"Monitor/User/Heartbeat: {hasil['jumlah_monitor']}/"
          f"{hasil['jumlah_user']}/{hasil['jumlah_heartbeat']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
