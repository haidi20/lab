from __future__ import annotations

import socket
import threading
import unittest

from modules.telegram_store.client import DigiflazzClient

class DeadProxyTests(unittest.TestCase):
    """Proxy yang mati harus gagal koneksi, bukan diam-diam direct."""

    def test_dead_proxy_fails_with_connection_error_not_direct_call(self) -> None:
        # Ambil port bebas lalu tutup lagi: tidak ada listener di sana.
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        client = DigiflazzClient(
            username="u",
            api_key="k",
            base_url="http://127.0.0.1:9",
            proxy_url=f"http://127.0.0.1:{port}",
            timeout=2,
        )

        with self.assertRaises(RuntimeError) as context:
            client.balance()

        self.assertIn("Koneksi Digiflazz gagal", str(context.exception))

if __name__ == "__main__":
    unittest.main()
