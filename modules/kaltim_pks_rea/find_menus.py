import re
import sys

h = open(sys.argv[1], encoding="utf-8", errors="replace").read()
pat = r"<(footer|aside|div|ul|section)[^>]*(menu|footer|widget|side)[^>]*>"
for m in re.finditer(pat, h, re.I):
    print(m.start(), m.group(0)[:170])
