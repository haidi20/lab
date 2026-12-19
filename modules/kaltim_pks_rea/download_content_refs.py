"""Download every upload URL referenced from post/page content."""
import json
import os
import random
import re
import time
import urllib.request
from collections import Counter
from urllib.parse import unquote, urlparse

BASE_DIR = r"D:\projects\lab\modules\kaltim_pks_rea\mirror"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}
posts = json.load(open("all_posts.json", encoding="utf-8"))
pages = json.load(open("all_pages.json", encoding="utf-8"))
refs = set()
for p in posts + pages:
    for u in re.findall(r'https://kaltim\.pks\.id/wp-content/uploads/[^\s"\'\\)>]+', p["content"]["rendered"]):
        refs.add(u)
report = {}
for u in sorted(refs):
    p = urlparse(u)
    dest = os.path.join(BASE_DIR, p.netloc, unquote(p.path.lstrip("/")))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        report[u] = {"status": "cached", "bytes": os.path.getsize(dest)}
        continue
    try:
        req = urllib.request.Request(u, headers=UA)
        with urllib.request.urlopen(req, timeout=90) as r:
            body = r.read()
            status = r.status
        open(dest, "wb").write(body)
        report[u] = {"status": status, "bytes": len(body)}
    except Exception as e:  # noqa: BLE001
        report[u] = {"status": "error", "error": f"{type(e).__name__}: {e}"}
    time.sleep(0.5 + random.random() * 0.8)
json.dump(report, open("download_report_content_refs.json", "w", encoding="utf-8"), indent=1)
print("refs", len(report), Counter(str(v.get("status")) for v in report.values()))
