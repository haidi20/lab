import json
import re
from collections import Counter
from urllib.parse import urlparse

posts = json.load(open("all_posts.json", encoding="utf-8"))
pages = json.load(open("all_pages.json", encoding="utf-8"))
media = json.load(open("all_media.json", encoding="utf-8"))
cats = json.load(open("all_categories.json", encoding="utf-8"))
tags = json.load(open("all_tags.json", encoding="utf-8"))
users = json.load(open("all_users.json", encoding="utf-8"))

print("posts", len(posts), "pages", len(pages), "media", len(media), "cats", len(cats), "tags", len(tags), "users", len(users))

content_chars = sum(len(p["content"]["rendered"]) for p in posts + pages)
excerpt_chars = sum(len(p["excerpt"]["rendered"]) for p in posts + pages)
print("content.rendered chars:", content_chars, " excerpt chars:", excerpt_chars)

print("\n== POST TYPES ==", Counter(p["type"] for p in posts + pages))
print("== STATUS ==", Counter(p["status"] for p in posts + pages))
print("== PAGES (title, slug, template, parent) ==")
for p in pages:
    print(f"  {p['id']:>5} parent={p.get('parent')} tmpl={p.get('template')} {p['title']['rendered'][:60]!r} /{p['slug']}/")

print("\n== CATEGORIES ==")
for c in cats:
    print(f"  {c['id']} {c['name']} count={c['count']} /{c['slug']}/")
print("== TAGS ==")
for c in tags:
    print(f"  {c['id']} {c['name']} count={c['count']}")
print("== USERS ==", [(u["id"], u["name"], u["slug"]) for u in users])

print("\n== MEDIA ==")
mime = Counter(m["mime_type"] for m in media)
print("mime:", dict(mime))
ext = Counter(urlparse(m["source_url"]).path.rsplit(".", 1)[-1].lower() for m in media)
print("ext:", dict(ext))
dirs = Counter("/".join(urlparse(m["source_url"]).path.split("/")[4:-1]) for m in media)
print("upload dirs:", dict(dirs))
sized = [m for m in media if (m.get("media_details") or {}).get("filesize")]
tot = sum(m["media_details"]["filesize"] for m in sized)
print(f"media with size metadata: {len(sized)}/{len(media)}  total {tot/1e6:.1f} MB")
unsized = [m for m in media if not (m.get("media_details") or {}).get("filesize")]
print("unsized mimes:", Counter(m["mime_type"] for m in unsized))
sizes = sorted(((m["media_details"]["filesize"], m["source_url"]) for m in sized), reverse=True)[:8]
for s, u in sizes:
    print(f"  {s/1e6:8.2f} MB  {u}")

# media referenced in post/page content vs uploaded library
refs = set()
for p in posts + pages:
    for u in re.findall(r'https://kaltim\.pks\.id/wp-content/uploads/[^\s"\'\\)>]+', p["content"]["rendered"]):
        refs.add(u)
print("\nunique upload URLs referenced in content:", len(refs))
lib = {m["source_url"] for m in media}
print("referenced but not in media library list:", len([r for r in refs if r not in lib]))

feat = [p for p in posts + pages if p.get("featured_media")]
print("posts/pages with featured image:", len(feat))
