"""Tests untuk modules/uptime_kuma/backup_db.py.

Server Uptime Kuma yang jalan di port 3001 memakai DB live di
`D:\\learns\\uptime-kuma\\data\\kuma.db` (mode WAL). Backup harus konsisten
walaupun server sedang menulis, dan disimpan sebagai dump SQL di folder
modul ini mengikuti konvensi `uptime_kuma_backup_YYYY-MM-DD.sql`.
"""
import datetime
import importlib
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

backup = importlib.import_module("modules.uptime_kuma.backup_db")


def buat_db(path, wal=False):
    con = sqlite3.connect(path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.execute(
        "CREATE TABLE [monitor] ([id] INTEGER PRIMARY KEY, [name] TEXT, [active] BOOLEAN)"
    )
    con.execute("CREATE TABLE [heartbeat] ([id] INTEGER PRIMARY KEY, [monitor_id] INT, [status] INT)")
    con.execute("CREATE TABLE [user] ([id] INTEGER PRIMARY KEY, [username] TEXT)")
    con.execute("INSERT INTO [user] ([username]) VALUES ('admin')")
    for i in range(3):
        con.execute(
            "INSERT INTO [monitor] ([name], [active]) VALUES (?, 1)", (f"monitor-{i}",)
        )
        con.execute(
            "INSERT INTO [heartbeat] ([monitor_id], [status]) VALUES (?, 1)", (i + 1,)
        )
    con.commit()
    con.close()


class TestNamaDanPath(unittest.TestCase):
    def test_nama_file_mengikuti_tanggal(self) -> None:
        hasil = backup.nama_dump(datetime.datetime(2026, 12, 8, 17, 20))
        self.assertEqual(hasil, "uptime_kuma_backup_2026-12-08.sql")

    def test_folder_tujuan_default_di_dalam_modul(self) -> None:
        folder = backup.folder_tujuan_default()
        self.assertTrue(os.path.isdir(folder))
        self.assertTrue(folder.endswith("uptime_kuma"))

    def test_sumber_bisa_dioverride_env(self) -> None:
        with mock.patch.dict(os.environ, {"KUMA_DB": "D:/x/kuma.db"}):
            self.assertEqual(backup.sumber_default(), "D:/x/kuma.db")

    def test_sumber_dari_env_data_dir(self) -> None:
        with mock.patch.dict(os.environ, {"KUMA_DATA_DIR": "D:/y"}, clear=False):
            os.environ.pop("KUMA_DB", None)
            self.assertEqual(backup.sumber_default(), os.path.join("D:/y", "kuma.db"))


class TestDump(unittest.TestCase):
    def test_dump_berisi_semua_tabel_dan_baris(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "kuma.db")
            buat_db(sumber)
            sql, ringkasan = backup.buat_dump(sumber)
            self.assertIn("CREATE TABLE [monitor]", sql)
            self.assertIn("INSERT INTO [monitor]", sql)
            self.assertIn("monitor-2", sql)
            self.assertEqual(ringkasan["jumlah_tabel"], 3)

    def test_dump_membaca_data_dari_wal(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "kuma.db")
            buat_db(sumber, wal=True)
            sql, _ = backup.buat_dump(sumber)
            self.assertIn("monitor-0", sql)

    def test_ringkasan_berisi_integritas_dan_jumlah_monitor(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "kuma.db")
            buat_db(sumber)
            _, ringkasan = backup.buat_dump(sumber)
            self.assertEqual(ringkasan["integritas"], "ok")
            self.assertEqual(ringkasan["jumlah_monitor"], 3)

    def test_sumber_tidak_ada_menghasilkan_galat_jelas(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileNotFoundError):
                backup.buat_dump(os.path.join(folder, "tidak-ada.db"))

    def test_bukan_db_sqlite_menghasilkan_galat_jelas(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "rusak.db")
            with open(sumber, "w", encoding="utf-8") as berkas:
                berkas.write("bukan database")
            with self.assertRaises(ValueError):
                backup.buat_dump(sumber)


class TestJalankan(unittest.TestCase):
    def test_file_ditulis_dengan_nama_tanggal(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "kuma.db")
            buat_db(sumber)
            tujuan = os.path.join(folder, "backup")

            hasil = backup.jalankan_backup(
                sumber=sumber,
                folder=tujuan,
                waktu=datetime.datetime(2026, 12, 8, 17, 20),
            )

            self.assertTrue(os.path.exists(hasil["path"]))
            self.assertTrue(hasil["path"].endswith("uptime_kuma_backup_2026-12-08.sql"))
            with open(hasil["path"], encoding="utf-8") as berkas:
                self.assertIn("CREATE TABLE [monitor]", berkas.read())
            self.assertEqual(hasil["jumlah_monitor"], 3)

    def test_folder_tujuan_dibuat_bila_belum_ada(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "kuma.db")
            buat_db(sumber)
            tujuan = os.path.join(folder, "belum", "ada")
            hasil = backup.jalankan_backup(sumber=sumber, folder=tujuan)
            self.assertTrue(os.path.isdir(tujuan))
            self.assertTrue(os.path.exists(hasil["path"]))

    def test_tidak_menimpa_tanpa_flag_timpa(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "kuma.db")
            buat_db(sumber)
            tujuan = os.path.join(folder, "backup")
            waktu = datetime.datetime(2026, 12, 8, 17, 20)

            backup.jalankan_backup(sumber=sumber, folder=tujuan, waktu=waktu)
            with self.assertRaises(FileExistsError):
                backup.jalankan_backup(sumber=sumber, folder=tujuan, waktu=waktu)

    def test_flag_timpa_menulis_ulang(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            sumber = os.path.join(folder, "kuma.db")
            buat_db(sumber)
            tujuan = os.path.join(folder, "backup")
            waktu = datetime.datetime(2026, 12, 8, 17, 20)

            backup.jalankan_backup(sumber=sumber, folder=tujuan, waktu=waktu)
            hasil = backup.jalankan_backup(
                sumber=sumber, folder=tujuan, waktu=waktu, timpa=True
            )
            self.assertTrue(os.path.exists(hasil["path"]))


if __name__ == "__main__":
    unittest.main()
