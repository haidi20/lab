import json
import re
import urllib.request
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

BASE = "https://kaltim.pks.id"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
        self.srcs = []
        self.styles = 0
        self.scripts_inline = 0
        self.imgs = []
        self.in_nav = 0
        self.nav_links = []
        self.nav_depth = []
        self._stack = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "nav":
            self.in_nav += 1
        if tag == "a" and a.get("href"):
            self.hrefs.append(a["href"])
            if self.in_nav:
                self.nav_links.append((a["href"], self.in_nav))
        if tag in ("script", "img", "iframe", "source", "link"):
            if a.get("src"):
                self.srcs.append((tag, a["src"]))
            if a.get("href") and tag == "link":
                self.srcs.append((tag, a["href"]))
            if a.get("srcset"):
                self.srcs.append((tag + "-srcset", a["srcset"]))
        if tag == "style":
            self.styles += 1
        if tag == "script" and not a.get("src"):
            self.scripts_inline += 1
        if tag == "img":
            self.imgs.append(a.get("src") or a.get("data-src") or "")

    def handle_endtag(self, tag):
        if tag == "nav" and self.in_nav:
            self.in_nav -= 1


def main():
    home = open(r"D:\projects\lab\modules\kaltim_pks_rea\mirror\kaltim.pks.id\index.html", encoding="utf-8", errors="replace").read()
    p = Links()
    p.feed(home)
    print("== NAV LINKS (home) ==")
    for href, depth in p.nav_links:
        print(f"  depth={depth} {href}")

    page_urls = sorted({urljoin(BASE, h) for h in p.hrefs if h.startswith(BASE) or h.startswith("/")})
    print("\n== UNIQUE INTERNAL LINKS ON HOME:", len(page_urls))

    # asset URLs from home
    assets = set()
    for tag, val in p.srcs:
        if tag == "img-srcset" or tag == "source-srcset":
            for part in val.split(","):
                u = part.strip().split(" ")[0]
                if u:
                    assets.add(urljoin(BASE, u))
        elif val and not val.startswith("data:") and not val.startswith("#"):
            assets.add(urljoin(BASE, val))
    for img in p.imgs:
        if img and not img.startswith("data:"):
            assets.add(urljoin(BASE, img))

    print("== ASSET URLS REFERENCED ON HOME:", len(assets))
    ext = Counter(urlparse(u).path.rsplit(".", 1)[-1].lower() if "." in urlparse(u).path else "none" for u in assets)
    print("   by extension:", dict(ext))

    # fetch each internal page and collect assets/status
    all_assets = set(assets)
    status_counts = Counter()
    page_results = {}
    for u in page_urls:
        try:
            st, body = get(u)
            status_counts[st] += 1
            text = body.decode("utf-8", "replace")
            q = Links()
            q.feed(text)
            page_results[u] = {"status": st, "bytes": len(body)}
            for tag, val in q.srcs:
                if tag.endswith("srcset"):
                    for part in val.split(","):
                        v = part.strip().split(" ")[0]
                        if v:
                            all_assets.add(urljoin(u, v))
                elif val and not val.startswith("data:") and not val.startswith("#"):
                    all_assets.add(urljoin(u, val))
            for img in q.imgs:
                if img and not img.startswith("data:"):
                    all_assets.add(urljoin(u, img))
        except Exception as e:  # noqa: BLE001
            status_counts["error:" + type(e).__name__] += 1
            page_results[u] = {"status": str(e)}
    print("\n== PAGE FETCH STATUS:", dict(status_counts))
    print("== TOTAL UNIQUE ASSET URLS ACROSS PAGES:", len(all_assets))
    ext2 = Counter(urlparse(u).path.rsplit(".", 1)[-1].lower() if "." in urlparse(u).path else "none" for u in all_assets)
    print("   by extension:", dict(ext2))

    json.dump({"pages": page_results, "assets": sorted(all_assets), "nav": p.nav_links},
              open(r"D:\projects\lab\modules\kaltim_pks_rea\site_map.json", "w", encoding="utf-8"), indent=1)
    print("\nwrote site_map.json")


if __name__ == "__main__":
    main()
