import json

media = []
for f in ("all_media.json",):
    media += json.load(open(f, encoding="utf-8"))
for off in (100, 200, 300):
    try:
        media += json.load(open(f"media_off_{off}.json", encoding="utf-8"))
    except FileNotFoundError:
        pass
seen, out = set(), []
for m in media:
    if m["id"] not in seen:
        seen.add(m["id"])
        out.append(m)
json.dump(out, open("media_known.json", "w", encoding="utf-8"), ensure_ascii=False)
for m in out:
    print(m["id"], m["source_url"])
