"""Isi 34 artikel yang belum punya data REST dengan mengekstrak HTML mirror.

Output: posts_from_mirror.json dan all_posts_merged.json (134 artikel).
"""
import html
import json
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
MIRROR = os.path.join(ROOT, "mirror", "kaltim.pks.id")


def clean(raw: str) -> str:
    text = re.sub(r"<script.*?</script>", "", raw, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text)


def extract(slug: str) -> dict | None:
    path = os.path.join(MIRROR, slug, "index.html")
    if not os.path.exists(path):
        return None
    doc = open(path, encoding="utf-8", errors="replace").read()
    pid = re.search(r'postid-(\d+)', doc)
    title = re.search(r'<h1 class="post-title entry-title"><a[^>]*>(.*?)</a></h1>', doc, re.S)
    published = re.search(r'article:published_time" content="([^"]+)"', doc)
    modified = re.search(r'article:modified_time" content="([^"]+)"', doc)
    cats = re.findall(r'<a href="https://kaltim\.pks\.id/category/[^"]*"[^>]*class="term-[^"]*">(.*?)</a>', doc)
    featured = re.search(r'<figure class="post-image[^"]*">.*?<img[^>]*src="([^"]+)"[^>]*alt="([^"]*)"', doc, re.S)
    start = doc.find('<div class="entry-content">')
    end = doc.find("<!-- /.entry-content -->", start)
    body = doc[start:end] if start >= 0 and end > start else ""
    body = body.replace("<!--themify_builder_content-->", "").replace("<!--/themify_builder_content-->", "")
    body = re.sub(r'<div class="addtoany_share.*', "", body, flags=re.S)
    body = body.replace('<div class="entry-content">', "")
    body = re.sub(r"\n\s*\n+", "\n\n", body).strip()
    gallery = re.findall(r'<a[^>]*href="(https://kaltim\.pks\.id/wp-content/uploads/[^"]+)"', body)
    videos = re.findall(r'<iframe[^>]*src="(https?://[^"]+)"', body)
    return {
        "id": int(pid.group(1)) if pid else None,
        "slug": slug,
        "link": f"https://kaltim.pks.id/{slug}/",
        "date": published.group(1) if published else None,
        "modified": modified.group(1) if modified else None,
        "title": {"rendered": html.unescape(title.group(1).strip()) if title else None},
        "categories_names": [html.unescape(c) for c in cats],
        "featured_image_url": html.unescape(featured.group(1)) if featured else None,
        "featured_image_alt": html.unescape(featured.group(2)) if featured else None,
        "content": {"rendered": body},
        "content_text": re.sub(r"\n\s*\n+", "\n\n", clean(body)).strip(),
        "gallery_images": gallery,
        "video_embeds": videos,
        "source": "mirror-html",
    }


def main() -> None:
    posts = json.load(open(os.path.join(ROOT, "all_posts.json"), encoding="utf-8"))
    have = {p["link"].rstrip("/") for p in posts}
    sitemap = open(os.path.join(ROOT, "sitemap_posts-post-1.xml"), encoding="utf-8").read()
    urls = [u.rstrip("/") for u in re.findall(r"<loc>(.*?)</loc>", sitemap)]
    missing = [u for u in urls if u not in have]
    extracted = []
    failed = []
    for url in missing:
        slug = url.split("kaltim.pks.id/", 1)[1]
        item = extract(slug)
        if item and item["id"] and (item["content_text"] or item["gallery_images"] or item["video_embeds"]):
            extracted.append(item)
        else:
            failed.append(slug)
    json.dump(extracted, open(os.path.join(ROOT, "posts_from_mirror.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    merged = posts + extracted
    merged.sort(key=lambda p: p.get("date") or "")
    json.dump(merged, open(os.path.join(ROOT, "all_posts_merged.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"missing={len(missing)} extracted={len(extracted)} failed={len(failed)} merged_total={len(merged)}")
    for slug in failed:
        print("FAILED", slug)
    for item in extracted[:2]:
        print(item["id"], item["date"], item["title"]["rendered"], "chars=", len(item["content_text"]), "cats=", item["categories_names"])


if __name__ == "__main__":
    main()
