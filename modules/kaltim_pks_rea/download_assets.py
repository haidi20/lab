"""Download every observed page and asset URL slowly, recording HTTP status."""
import json
import os
import random
import time
import urllib.request
from urllib.parse import unquote, urlparse

BASE_DIR = r"D:\projects\lab\modules\kaltim_pks_rea\mirror"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}
ledger = json.load(open("asset_ledger.json", encoding="utf-8"))

urls = []
for u, rec in ledger.items():
    host = urlparse(u).netloc
    if host.endswith("kaltim.pks.id") or rec.get("resource_type") == "document":
        urls.append(u)
urls = sorted(set(urls))
start = int(os.environ.get("START", "0"))
count = int(os.environ.get("COUNT", str(len(urls))))
urls = urls[start:start + count]

report = {}
for i, u in enumerate(urls, start):
    p = urlparse(u)
    rel = unquote(p.path.lstrip("/")) or "index.html"
    if p.query:
        rel += "__" + unquote(p.query).replace("/", "_").replace("&", "_").replace("=", "-").replace("?", "_").replace("%", "_")[:120]
    if rel.endswith("/"):
        rel += "index.html"
    dest = os.path.join(BASE_DIR, p.netloc, rel.replace(":", "_"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        report[u] = {"status": "cached", "bytes": os.path.getsize(dest)}
        continue
    try:
        req = urllib.request.Request(u, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            ctype = r.headers.get("Content-Type", "")
            status = r.status
        if b"One moment, please" in body[:5000] or "One moment, please" in body[:5000].decode("utf-8", "ignore"):
            report[u] = {"status": "challenge", "bytes": len(body)}
            print(f"{i:4d} CHALLENGE {u}", flush=True)
        else:
            open(dest, "wb").write(body)
            report[u] = {"status": status, "bytes": len(body), "content_type": ctype}
            print(f"{i:4d} {status} {len(body):9d} {u[:120]}", flush=True)
    except Exception as e:  # noqa: BLE001
        report[u] = {"status": "error", "error": f"{type(e).__name__}: {e}"}
        print(f"{i:4d} ERROR {u} {type(e).__name__}", flush=True)
    time.sleep(0.6 + random.random() * 0.9)

name = f"download_report_{start}_{start + count}.json"
json.dump(report, open(name, "w", encoding="utf-8"), indent=1)
print("wrote", name)
