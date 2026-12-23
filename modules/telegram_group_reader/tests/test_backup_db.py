"""Tests untuk modules/telegram_group_reader/backup_db.py."""

import datetime
import importlib
import os
import tempfile
import unittest
from unittest import mock

backup = importlib.import_module("modules.telegram_group_reader.backup_db")


class FakeCursor:
    def __init__(self, tables: dict[str, dict[str, object]]) -> None:
        self._tables = tables
        self._result: list[tuple[object, ...]] = []
        self._description: list[tuple[str, ...]] = []
        self.executed: list[str] = []
        self.closed = False

    def execute(self, sql: str) -> None:
        self.executed.append(sql)
        if sql == "SHOW TABLES":
            self._result = [(nama,) for nama in self._tables]
            self._description = [("Tables_in_telegram_data",)]
            return
        if sql.startswith("SHOW CREATE TABLE "):
            nama = sql.split("`")[1]
            self._result = [(nama, f"CREATE TABLE `{nama}` (id BIGINT)")]
            self._description = [("Table",), ("Create Table",)]
            return
        if sql.startswith("SELECT * FROM "):
            nama = sql.split("`")[1]
            self._result = list(self._tables[nama]["rows"])
            self._description = [(kolom, None) for kolom in self._tables[nama]["columns"]]
            return
        raise AssertionError(f"SQL tidak terduga: {sql}")

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._result)

    def fetchone(self) -> tuple[object, ...]:
        return self._result[0] if self._result else ()

    @property
    def description(self) -> list[tuple[str, ...]]:
        return self._description

    def close(self) -> None:
        self.closed = True


class FakeConnection:
    def __init__(self, tables: dict[str, dict[str, object]]) -> None:
        self.cursor_instance = FakeCursor(tables)
        self.closed = False

    def cursor(self) -> FakeCursor:
        return self.cursor_instance

    def close(self) -> None:
        self.closed = True


def buat_koneksi_fake() -> FakeConnection:
    return FakeConnection(
        {
            "telegram_groups": {
                "columns": ["group_id", "title", "group_type"],
                "rows": [
                    ("1", "Grup 'AI'", "group"),
                ],
            },
            "telegram_messages": {
                "columns": [
                    "id",
                    "group_title",
                    "message_id",
                    "sender",
                    "text",
                    "created",
                ],
                "rows": [
                    (
                        1,
                        "Grup 'AI'",
                        10,
                        "haidi",
                        "baris\nkedua\\path",
                        datetime.datetime(2026, 12, 24, 1, 2, 3),
                    ),
                    (2, "Grup 'AI'", 11, "haidi", None, None),
                ],
            },
        }
    )


class TestNamaDanPath(unittest.TestCase):
    def test_nama_file_mengikuti_tanggal(self) -> None:
        hasil = backup.nama_dump(datetime.datetime(2026, 12, 24, 17, 20))
        self.assertEqual(hasil, "telegram_data_backup_2026-12-24.sql")

    def test_folder_tujuan_default_di_dalam_modul(self) -> None:
        folder = backup.folder_tujuan_default()
        self.assertTrue(os.path.isdir(folder))
        self.assertTrue(folder.endswith("telegram_group_reader"))


class TestDump(unittest.TestCase):
    def test_dump_berisi_semua_tabel_dan_baris(self) -> None:
        koneksi = buat_koneksi_fake()

        sql, ringkasan = backup.buat_dump(koneksi, database="telegram_data")

        self.assertIn("CREATE TABLE `telegram_groups`", sql)
        self.assertIn("CREATE TABLE `telegram_messages`", sql)
        self.assertIn("INSERT INTO `telegram_groups`", sql)
        self.assertIn("INSERT INTO `telegram_messages`", sql)
        self.assertEqual(ringkasan["jumlah_tabel"], 2)
        self.assertEqual(ringkasan["jumlah_grup"], 1)
        self.assertEqual(ringkasan["jumlah_pesan"], 2)

    def test_dump_mengescape_kutip_backslash_dan_null(self) -> None:
        koneksi = buat_koneksi_fake()

        sql, _ = backup.buat_dump(koneksi, database="telegram_data")

        self.assertIn("'Grup ''AI'''", sql)
        self.assertIn("'baris\nkedua\\\\path'", sql)
        self.assertIn("NULL", sql)
        self.assertIn("'2026-12-24 01:02:03'", sql)


class TestRedaksiSecret(unittest.TestCase):
    def test_dump_meredaksi_api_key_di_teks_pesan(self) -> None:
        token_sk = "sk-" + "fake1234567890abcdef123456"
        token_gcp = "AQ." + "FakeServiceToken1234567890abcdef"
        koneksi = FakeConnection(
            {
                "telegram_messages": {
                    "columns": ["id", "text"],
                    "rows": [
                        (1, f"pakai {token_sk} dan {token_gcp}"),
                    ],
                },
            }
        )

        sql, _ = backup.buat_dump(koneksi, database="telegram_data")

        self.assertNotIn(token_sk, sql)
        self.assertNotIn(token_gcp, sql)
        self.assertIn("[REDACTED]", sql)
        self.assertIn("pakai", sql)
        self.assertIn("dan", sql)

    def test_teks_biasa_tidak_ikut_berubah(self) -> None:
        teks = "sk- pendek biasa & AQ. bukan token"
        self.assertEqual(backup._redaksi_secret(teks), teks)


class TestJalankanBackup(unittest.TestCase):
    def test_backup_menulis_file_di_folder_tujuan(self) -> None:
        koneksi = buat_koneksi_fake()
        with tempfile.TemporaryDirectory() as folder:
            hasil = backup.jalankan_backup(
                koneksi,
                database="telegram_data",
                folder=folder,
                waktu=datetime.datetime(2026, 12, 24, 17, 20),
            )
            path = os.path.join(folder, "telegram_data_backup_2026-12-24.sql")
            self.assertTrue(os.path.isfile(path))
            self.assertEqual(hasil["path"], path)
            self.assertGreater(hasil["ukuran"], 0)
            with open(path, encoding="utf-8") as berkas:
                isi = berkas.read()
            self.assertIn("INSERT INTO `telegram_messages`", isi)

    def test_backup_menolak_timpa_kecuali_diminta(self) -> None:
        koneksi = buat_koneksi_fake()
        with tempfile.TemporaryDirectory() as folder:
            backup.jalankan_backup(
                koneksi,
                database="telegram_data",
                folder=folder,
                waktu=datetime.datetime(2026, 12, 24),
            )
            with self.assertRaises(FileExistsError):
                backup.jalankan_backup(
                    koneksi,
                    database="telegram_data",
                    folder=folder,
                    waktu=datetime.datetime(2026, 12, 24),
                )
            hasil = backup.jalankan_backup(
                koneksi,
                database="telegram_data",
                folder=folder,
                waktu=datetime.datetime(2026, 12, 24),
                timpa=True,
            )
            self.assertGreater(hasil["ukuran"], 0)


class TestMain(unittest.TestCase):
    def test_main_mode_cek_tidak_menulis_file(self) -> None:
        koneksi = buat_koneksi_fake()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
            backup, "_koneksi_dari_env", return_value=koneksi
        ):
            kode = backup.main(["--folder", folder, "--cek"])
            self.assertEqual(kode, 0)
            self.assertEqual(os.listdir(folder), [])
            self.assertTrue(koneksi.closed)


if __name__ == "__main__":
    unittest.main()
