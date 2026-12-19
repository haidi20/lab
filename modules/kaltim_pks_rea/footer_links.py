import re
import sys

h = open(sys.argv[1], encoding="utf-8", errors="replace").read()
start = h.find('id="footerwrap"')
foot = h[start:]
for href, label in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', foot, re.S):
    label = re.sub(r"<[^>]+>", " ", label)
    label = re.sub(r"\s+", " ", label).strip()
    print(f"{label[:50]:50s} -> {href}")
