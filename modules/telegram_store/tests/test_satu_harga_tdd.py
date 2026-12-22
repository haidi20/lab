from __future__ import annotations

import unittest

from modules.telegram_store.bot import (
    compact_product_name,
    format_product_list,
    format_start_dashboard,
    product_keypad,
    product_button_labels,
    start_dashboard_keyboard,
)
from modules.telegram_store.tests.helpers import product


class CompactProductNameTests(unittest.TestCase):
    """Nominal di dalam nama produk ditulis ringkas supaya tidak terbaca harga."""

    def test_nominal_ribuan_menjadi_k(self) -> None:
        self.assertEqual("PLN 20K", compact_product_name("PLN 20.000"))
        self.assertEqual("Axis 5K", compact_product_name("Axis 5.000"))
        self.assertEqual("by.U 10K", compact_product_name("by.U 10.000"))

    def test_nominal_jutaan_menjadi_jt(self) -> None:
        self.assertEqual("PLN 1JT", compact_product_name("PLN 1.000.000"))

    def test_nama_tanpa_nominal_dibiarkan(self) -> None:
        self.assertEqual(
            "Smartfren Data Unlimited 2 GB 28 Hari",
            compact_product_name("Smartfren Data Unlimited 2 GB 28 Hari"),
        )

    def test_ukuran_data_bukan_harga(self) -> None:
        # "2.5 GB" bukan nominal rupiah, jadi tidak boleh dipadatkan.
        self.assertEqual(
            "Axis Data Jawa 2.5 GB 5 Hari",
            compact_product_name("Axis Data Jawa 2.5 GB 5 Hari"),
        )

    def test_nominal_di_tengah_tidak_disentuh(self) -> None:
        self.assertEqual(
            "Indosat Freedom Internet 3 GB 28 Hari",
            compact_product_name("Indosat Freedom Internet 3 GB 28 Hari"),
        )


class SatuHargaTests(unittest.TestCase):
    """Satu produk hanya menampilkan satu angka rupiah: harga jual."""

    def test_daftar_produk_tidak_menampilkan_rupiah_ganda(self) -> None:
        text = format_product_list(
            [{**product("pln20", "PLN 20.000", price=21_260), "sale_price": 23_598}]
        )

        self.assertEqual(1, text.count("Rp "))
        self.assertIn("PLN 20K", text)
        self.assertNotIn("20.000", text)

    def test_dashboard_tidak_menampilkan_rupiah_ganda(self) -> None:
        text = format_start_dashboard(
            120_000,
            [{**product("pln20", "PLN 20.000", price=21_260), "sale_price": 23_598}],
            bot_username="@hn_assistent_bot",
        )

        product_section = text.split("<b>Pilih Produk</b>", 1)[1]
        self.assertEqual(1, product_section.count("Rp "))
        self.assertIn("PLN 20K", product_section)

    def test_nama_produk_tetap_unik_untuk_semua_varian(self) -> None:
        products = [
            {**product("axis5", "Axis 5.000", brand="AXIS"), "sale_price": 6_549},
            {**product("axis10", "Axis 10.000", brand="AXIS"), "sale_price": 12_201},
        ]
        text = format_product_list(products)

        self.assertIn("Axis 5K", text)
        self.assertIn("Axis 10K", text)


class LabelTombolTests(unittest.TestCase):
    """Tombol membawa nama produk, dan tidak pernah memuat angka rupiah."""

    def test_tombol_dashboard_memakai_nama_bukan_angka(self) -> None:
        markup = start_dashboard_keyboard(
            [{**product("pln20", "PLN 20.000"), "sale_price": 23_598}]
        )
        labels = [b["text"] for row in markup["inline_keyboard"] for b in row]

        self.assertIn("PLN 20K", labels)
        self.assertNotIn("1", labels)

    def test_label_tombol_tidak_memuat_rupiah(self) -> None:
        markup = start_dashboard_keyboard(
            [{**product("pln20", "PLN 20.000"), "sale_price": 23_598}]
        )
        labels = [b["text"] for row in markup["inline_keyboard"] for b in row]

        for label in labels:
            self.assertNotIn("Rp", label)

    def test_label_panjang_dipotong_dengan_elipsis(self) -> None:
        markup = start_dashboard_keyboard(
            [
                {
                    **product(
                        "xlhot",
                        "Aktivasi Voucher XL XTRA HotRod Special 3 GB 10 Hari",
                    ),
                    "sale_price": 40_000,
                }
            ]
        )
        label = markup["inline_keyboard"][0][0]["text"]

        self.assertLessEqual(len(label), 24)
        self.assertTrue(label.endswith("…"))

    def test_callback_berversi_dan_berisi_indeks_bukan_nama(self) -> None:
        markup = start_dashboard_keyboard(
            [
                {**product("a", "Axis 5.000"), "sale_price": 6_549},
                {**product("b", "Axis 10.000"), "sale_price": 12_201},
            ]
        )
        callbacks = [b["callback_data"] for row in markup["inline_keyboard"] for b in row]

        self.assertEqual(
            ["v1:item:1", "v1:item:2"],
            [data for data in callbacks if data.startswith("v1:item:")][:2],
        )
        for data in callbacks:
            self.assertLessEqual(len(data.encode()), 64)

    def test_keypad_produk_tetap_angka_untuk_input(self) -> None:
        # Reply keyboard dipakai untuk memilih nomor; isinya tetap angka.
        markup = product_keypad(
            [{**product("a", "Axis 5.000"), "sale_price": 6_549}]
        )

        self.assertEqual("1", markup["keyboard"][0][0]["text"])

    def test_label_panjang_yang_mirip_tetap_unik(self) -> None:
        products = [
            {**product("isat25", "Indosat Freedom Internet 2.5 GB 5 Hari"), "sale_price": 1},
            {**product("isat3", "Indosat Freedom Internet 3 GB 28 Hari"), "sale_price": 2},
            {**product("isat55", "Indosat Freedom Internet 5.5 GB 28 Hari"), "sale_price": 3},
        ]
        labels = product_button_labels(products)

        self.assertEqual(3, len(set(labels)))
        for label in labels:
            self.assertLessEqual(len(label), 24)


if __name__ == "__main__":
    unittest.main()
