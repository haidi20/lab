#!/usr/bin/env python
"""Build a REA browser scenario that walks every sitemap URL at a human pace."""
import json
import re
import sys

urls = []
for f in ("sitemap_posts-page-1.xml", "sitemap_posts-post-1.xml"):
    try:
        urls += re.findall(r"<loc>(.*?)</loc>", open(f, encoding="utf-8").read())
    except FileNotFoundError:
        pass
urls = [u for u in dict.fromkeys(urls)]
batch = int(sys.argv[1]) if len(sys.argv) > 1 else 0
size = int(sys.argv[2]) if len(sys.argv) > 2 else len(urls)
chunk = urls[batch * size:(batch + 1) * size]

actions = []
for i, u in enumerate(chunk):
    actions.append({"step_id": f"goto-{i:03d}", "action": "goto", "destination": {"url": u}, "wait_until": "load"})
    actions.append({"step_id": f"settle-{i:03d}", "action": "wait_for_timeout", "duration_ms": 2500})

scenario = {
    "browser": {
        "mode": "connect",
        "cdp_endpoint": "http://127.0.0.1:9333",
        "target_id": json.load(open("target_id.json"))["target_id"],
    },
    "start_url": {"url": chunk[0] if chunk else "https://kaltim.pks.id/"},
    "environment": {"locale": "id-ID", "timezone": "Asia/Makassar"},
    "capture": {
        "after_each_step": [],
        "at_end": ["url"],
        "events": ["console", "page-errors", "network", "frames"],
        "network": {"request_body": False, "response_body": False, "header_values": False},
        "limits": {"max_network_transactions": 1024, "max_events": 10000},
    },
    "actions": actions,
}
out = f"scenario_crawl_{batch}.json"
json.dump(scenario, open(out, "w", encoding="utf-8"), indent=1)
print(out, "urls:", len(chunk))
