"""Show one content item: text + photo, taken from saved REST data and mirror."""
import json
import os
import re

posts = json.load(open("all_posts.json", encoding="utf-8"))
p = posts[0]

print("id:", p["id"], " date:", p["date"], " slug:", p["slug"])
print("title:", re.sub("<[^>]+>", "", p["title"]["rendered"]))
print("link:", p["link"])
print("author id:", p["author"], " categories:", p["categories"], " featured_media:", p["featured_media"])

text = re.sub(r"<[^>]+>", "", p["content"]["rendered"])
text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
print("text chars:", len(text))
print("--- text (first 500 chars) ---")
print(text[:500])

imgs = re.findall(r"https://kaltim\.pks\.id/wp-content/uploads/[^\s\"'\\)>]+", p["content"]["rendered"])
print("images referenced in content:", len(imgs))

def local(u):
    return os.path.join("mirror", "kaltim.pks.id", u.split("kaltim.pks.id/", 1)[1])

for u in imgs[:3]:
    path = local(u)
    ok = os.path.exists(path)
    print(f"  {'OK ' if ok else 'MISS'} {os.path.getsize(path) if ok else 0:9d}  {u}")

# featured image via media library list
media = {m["id"]: m for m in json.load(open("media_known.json", encoding="utf-8"))}
fm = media.get(p["featured_media"])
if fm:
    path = local(fm["source_url"])
    print("featured image:", fm["source_url"])
    print("  saved:", os.path.exists(path), os.path.getsize(path) if os.path.exists(path) else 0, "bytes")
