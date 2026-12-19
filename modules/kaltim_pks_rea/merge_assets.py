import glob
import json
from collections import Counter
from urllib.parse import urlparse

seen = {}
per_page = {}
for f in sorted(glob.glob("rea_crawl_bundle_*.json")):
    d = json.load(open(f, encoding="utf-8"))
    r = d["records"][0]["normalized_result"]
    cur = None
    for step in r["steps"]:
        if step["action"] == "goto" and step.get("after_url"):
            cur = step["after_url"]["url"]
            per_page.setdefault(cur, set())
    for e in r["events"]["items"]:
        if e.get("kind") in ("request", "response"):
            u = e["url"]["url"]
            rec = seen.setdefault(u, {"request": 0, "response": 0, "status": None, "resource_type": None})
            rec[e["kind"]] += 1
            if e["kind"] == "response":
                rec["status"] = e.get("status")
                rec["resource_type"] = e.get("resource_type")

json.dump(seen, open("asset_ledger.json", "w", encoding="utf-8"), indent=1)
print("unique URLs observed:", len(seen))
print("by extension:", dict(Counter((urlparse(u).path.rsplit(".", 1)[-1].lower() if "." in urlparse(u).path.rsplit("/", 1)[-1] else "none") for u in seen)))
print("by origin:", dict(Counter(urlparse(u).netloc for u in seen)))
print("by resource type:", dict(Counter((v.get("resource_type") or "?") for v in seen.values())))
print("status codes:", dict(Counter(str(v.get("status")) for v in seen.values())))
