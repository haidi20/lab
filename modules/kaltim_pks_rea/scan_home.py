import re
import sys

path = sys.argv[1]
h = open(path, encoding="utf-8", errors="replace").read()
print("len", len(h))
for pat in [
    r"<title[^>]*>(.*?)</title>",
    r"<meta[^>]+name=['\"]generator['\"][^>]*>",
    r"<meta[^>]+name=['\"]description['\"][^>]*>",
]:
    print([m.group(0)[:300] for m in re.finditer(pat, h, re.S | re.I)][:5])

def uniq(pat):
    return sorted(set(re.findall(pat, h, re.I)))

print("scripts:", uniq(r"<script[^>]+src=['\"]([^'\"]+)"))
print("styles:", uniq(r"<link[^>]+href=['\"]([^'\"]+\.css[^'\"]*)"))
print("imgs:", len(re.findall(r"<img", h, re.I)), "srcset:", len(re.findall(r"srcset=", h, re.I)))
print("inline_style_blocks:", len(re.findall(r"<style", h, re.I)))
print("inline_script_blocks:", len(re.findall(r"<script(?![^>]*src)", h, re.I)))
print("menu_links:", uniq(r"<a[^>]+href=['\"](https://kaltim\.pks\.id[^'\"#]*)['\"][^>]*>")[:80])
