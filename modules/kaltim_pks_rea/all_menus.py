import glob
import re
from collections import Counter

counts = Counter()
where = {}
for f in glob.glob("mirror/kaltim.pks.id/*/index.html") + ["mirror/kaltim.pks.id/index.html"]:
    h = open(f, encoding="utf-8", errors="replace").read()
    nav = re.search(r'<nav id="main-nav-wrap".*?</nav>', h, re.S)
    if not nav:
        continue
    for href, label in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', nav.group(0), re.S):
        label = re.sub(r"<[^>]+>", "", label)
        label = re.sub(r"\s+", " ", label).strip()
        counts[(label, href)] += 1
        where.setdefault((label, href), f)

for (label, href), c in counts.most_common():
    print(f"{c:4d}  {label:40s} -> {href}")
