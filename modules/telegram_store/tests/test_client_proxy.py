from __future__ import annotations

import unittest
import urllib.request

from modules.telegram_store.client import DigiflazzClient

class DigiflazzProxyTests(unittest.TestCase):
    def test_no_proxy_uses_direct_opener(self) -> None:
        client = DigiflazzClient(username="u", api_key="k")

        proxies = [
            handler.proxies
            for handler in client.build_opener().handlers
            if isinstance(handler, urllib.request.ProxyHandler)
        ]

        self.assertTrue(all(not item for item in proxies))

    def test_proxy_url_routes_http_and_https(self) -> None:
        client = DigiflazzClient(
            username="u", api_key="k", proxy_url="http://10.0.0.5:8080"
        )

        proxies = [
            handler.proxies
            for handler in client.build_opener().handlers
            if isinstance(handler, urllib.request.ProxyHandler)
        ]

        self.assertTrue(proxies)
        self.assertEqual("http://10.0.0.5:8080", proxies[0]["http"])
        self.assertEqual("http://10.0.0.5:8080", proxies[0]["https"])

    def test_proxy_env_fallback_is_used_when_no_explicit_proxy(self) -> None:
        client = DigiflazzClient(
            username="u", api_key="k", proxy_url=None, environ={"DIGIFLAZZ_PROXY_URL": "http://p:3128"}
        )

        proxies = [
            handler.proxies
            for handler in client.build_opener().handlers
            if isinstance(handler, urllib.request.ProxyHandler)
        ]

        self.assertEqual("http://p:3128", proxies[0]["https"])

if __name__ == "__main__":
    unittest.main()
