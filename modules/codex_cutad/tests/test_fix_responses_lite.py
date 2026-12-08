"""Tests untuk modules/codex_cutad/fix_responses_lite.py.

Codex CLI 0.172 mengirim definisi tool sebagai item `additional_tools`
berisi namespace di dalam `input` bila entri katalog model punya
`use_responses_lite: true`. Node 9Router bertipe `apiType: "chat"`
(cd/tipr/gabung) belum menerjemahkan bentuk itu, sehingga model hanya
melihat namespace kosong dan semua tool call ditolak `unsupported call`.

Fix: matikan `use_responses_lite` untuk model yang lewat 9Router chat.
"""
import importlib
import json
import os
import tempfile
import unittest
from unittest import mock

fix = importlib.import_module("modules.codex_cutad.fix_responses_lite")


def katalog_contoh() -> dict:
    return {
        "models": [
            {"slug": "gpt-6.2-sol", "use_responses_lite": True},
            {"slug": "cd", "use_responses_lite": True, "shell_type": "unified_exec"},
            {"slug": "tipr", "use_responses_lite": True},
            {"slug": "gabung", "use_responses_lite": True},
            {"slug": "jero"},
        ]
    }


class TestDeteksi(unittest.TestCase):
    def test_entri_target_dengan_lite_true_terdeteksi(self) -> None:
        hasil = fix.entri_bermasalah(katalog_contoh(), ["cd", "tipr", "gabung"])
        self.assertEqual(hasil, ["cd", "tipr", "gabung"])

    def test_model_bawaan_openai_tidak_ikut_dilaporkan(self) -> None:
        hasil = fix.entri_bermasalah(katalog_contoh(), ["cd"])
        self.assertEqual(hasil, ["cd"])
        self.assertNotIn("gpt-6.2-sol", hasil)

    def test_model_tanpa_lite_tidak_dilaporkan(self) -> None:
        katalog = {"models": [{"slug": "cd", "use_responses_lite": False}]}
        self.assertEqual(fix.entri_bermasalah(katalog, ["cd"]), [])

    def test_model_tanpa_field_lite_dianggap_aman(self) -> None:
        katalog = {"models": [{"slug": "cd"}]}
        self.assertEqual(fix.entri_bermasalah(katalog, ["cd"]), [])

    def test_slug_tidak_ada_di_katalog_diabaikan(self) -> None:
        self.assertEqual(fix.entri_bermasalah(katalog_contoh(), ["tidak-ada"]), [])

    def test_target_default_mencakup_tiga_combo_9router(self) -> None:
        self.assertEqual(
            fix.target_default(), ("cd", "tipr", "gabung")
        )


class TestPerbaikan(unittest.TestCase):
    def test_lite_target_dimatikan(self) -> None:
        hasil = fix.matikan_lite(katalog_contoh(), ["cd", "tipr", "gabung"])
        peta = {m["slug"]: m for m in hasil["models"]}
        self.assertIs(peta["cd"]["use_responses_lite"], False)
        self.assertIs(peta["tipr"]["use_responses_lite"], False)
        self.assertIs(peta["gabung"]["use_responses_lite"], False)

    def test_model_bawaan_openai_tidak_diubah(self) -> None:
        hasil = fix.matikan_lite(katalog_contoh(), ["cd"])
        peta = {m["slug"]: m for m in hasil["models"]}
        self.assertIs(peta["gpt-6.2-sol"]["use_responses_lite"], True)

    def test_field_lain_tetap_utuh(self) -> None:
        hasil = fix.matikan_lite(katalog_contoh(), ["cd"])
        peta = {m["slug"]: m for m in hasil["models"]}
        self.assertEqual(peta["cd"]["shell_type"], "unified_exec")

    def test_katalog_tanpa_perubahan_tidak_ditulis_ulang(self) -> None:
        katalog = {"models": [{"slug": "cd", "use_responses_lite": False}]}
        hasil = fix.matikan_lite(katalog, ["cd"])
        self.assertEqual(hasil, katalog)


class TestTerapkan(unittest.TestCase):
    def test_file_diperbaiki_dan_dibackup(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "model-catalog.local.json")
            with open(path, "w", encoding="utf-8") as berkas:
                json.dump(katalog_contoh(), berkas)

            ringkasan = fix.terapkan(path, ["cd", "tipr", "gabung"])

            self.assertEqual(ringkasan["diubah"], ["cd", "tipr", "gabung"])
            self.assertTrue(os.path.exists(ringkasan["backup"]))
            with open(path, encoding="utf-8") as berkas:
                peta = {m["slug"]: m for m in json.load(berkas)["models"]}
            self.assertIs(peta["cd"]["use_responses_lite"], False)

    def test_mode_cek_tidak_menulis_apa_pun(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "model-catalog.local.json")
            asli = json.dumps(katalog_contoh())
            with open(path, "w", encoding="utf-8") as berkas:
                berkas.write(asli)

            ringkasan = fix.terapkan(path, ["cd"], cek_saja=True)

            self.assertEqual(ringkasan["diubah"], [])
            self.assertEqual(ringkasan["perlu_diperbaiki"], ["cd"])
            with open(path, encoding="utf-8") as berkas:
                self.assertEqual(berkas.read(), asli)

    def test_file_tidak_ada_menghasilkan_galat_jelas(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "tidak-ada.json")
            with self.assertRaises(FileNotFoundError):
                fix.terapkan(path, ["cd"])

    def test_json_rusak_menghasilkan_galat_jelas(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "rusak.json")
            with open(path, "w", encoding="utf-8") as berkas:
                berkas.write("{ bukan json")
            with self.assertRaises(ValueError):
                fix.terapkan(path, ["cd"])

    def test_path_bisa_dioverride_env(self) -> None:
        with mock.patch.dict(
            os.environ, {"CODEX_MODEL_CATALOG": "/tmp/katalog.json"}
        ):
            self.assertEqual(fix.path_katalog_default(), "/tmp/katalog.json")


if __name__ == "__main__":
    unittest.main()
