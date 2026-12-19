import json
import re
from collections import Counter
from urllib.parse import urlparse

posts = json.load(open("all_posts.json", encoding="utf-8"))
pages = json.load(open("all_pages.json", encoding="utf-8"))
media = json.load(open("all_media.json", encoding="utf-8"))

allp = posts + pages

print("== CONTENT BY TYPE ==")
for label, items in (("posts", posts), ("pages", pages)):
    chars = sum(len(p["content"]["rendered"]) for p in items)
    print(f"{label}: {len(items)} items, {chars/1e3:.0f}k chars content")

print("\n== EMBEDS / BLOCKS / SHORTCODES IN CONTENT ==")
text = "\n".join(p["content"]["rendered"] for p in allp)
print("wp-block- classes:", sum(1 for _ in re.finditer(r"wp-block-", text)))
print("shortcode-like [..]:", len(set(re.findall(r"\[([a-z_]+[^\]]{0,40})\]", text))))
print("shortcodes:", Counter(m.split(" ")[0].split("]")[0] for m in re.findall(r"\[([a-z_][^\]]{0,40})\]", text)).most_common(15))
print("embed iframes:", len(re.findall(r"<iframe", text)))
print("youtube:", len(re.findall(r"youtube", text, re.I)), "instagram:", len(re.findall(r"instagram", text, re.I)), "tiktok:", len(re.findall(r"tiktok", text, re.I)))
print("pdf links:", len(re.findall(r"\.pdf", text, re.I)))
print("mp3 audio:", len(re.findall(r"\.mp3", text, re.I)))

print("\n== FEATURED IMAGES (posts+pages) ==", sum(1 for p in allp if p.get("featured_media")))

print("\n== MEDIA PAGE 1 MIME/EXT ==")
print(Counter(m["mime_type"] for m in media))
print(Counter(urlparse(m["source_url"]).path.rsplit(".", 1)[-1].lower() for m in media))

print("\n== PDF/OTHER MEDIA IN CONTENT LINKS ==")
file_links = Counter()
for u in re.findall(r"https://kaltim\.pks\.id/wp-content/uploads/[^\s\"'\\)>]+", text):
    ext = urlparse(u).path.rsplit(".", 1)[-1].lower()
    file_links[ext] += 1
print(file_links.most_common(15))

print("\n== SAMPLE CONTENT WITH IFRAME/EMBED ==")
for p in allp:
    c = p["content"]["rendered"]
    if "<iframe" in c:
        m = re.search(r"<iframe[^>]+src=[\"']([^\"']+)", c)
        print(f"  /{p['slug']}/ -> {m.group(1)[:120] if m else '?'}")
        break
