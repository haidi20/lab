"""Download original media files from the WordPress media library list."""
import json
import os
import random
import time
import urllib.request
from urllib.parse import unquote, urlparse

BASE_DIR = r"D:\projects\lab\modules\kaltim_pks_rea\mirror"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}
media = json.load(open("media_known.json", encoding="utf-8"))
report = {}
for m in media:
    u = m["source_url"]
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
        print(f"{m['id']:5d} {status} {len(body):9d} {u}", flush=True)
    except Exception as e:  # noqa: BLE001
        report[u] = {"status": "error", "error": f"{type(e).__name__}: {e}"}
        print(f"{m['id']:5d} ERROR {u} {type(e).__name__}", flush=True)
    time.sleep(0.8 + random.random() * 1.2)
json.dump(report, open("download_report_media.json", "w", encoding="utf-8"), indent=1)
print("done")
