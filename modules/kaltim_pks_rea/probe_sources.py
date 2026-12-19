"""Probe which source files of the theme/plugin tree are retrievable, slowly."""
import os
import random
import time
import urllib.request

BASE = "https://kaltim.pks.id"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}
OUT = r"D:\projects\lab\modules\kaltim_pks_rea\probe_sources"
os.makedirs(OUT, exist_ok=True)

paths = [
    "wp-content/themes/themify-ultra/style.css",
    "wp-content/themes/themify-ultra/functions.php",
    "wp-content/themes/themify-ultra/header.php",
    "wp-content/themes/themify-ultra/footer.php",
    "wp-content/themes/themify-ultra/index.php",
    "wp-content/themes/themify-ultra/page.php",
    "wp-content/themes/themify-ultra/single.php",
    "wp-content/themes/themify-ultra/searchform.php",
    "wp-content/themes/themify-ultra/theme-config.php",
    "wp-content/themes/themify-ultra/skins/index.php",
    "wp-content/themes/themify-ultra/skins/parallax/index.php",
    "wp-content/themes/themify-ultra/themify/themify.php",
    "wp-content/themes/themify-ultra/themify/class-themify.php",
    "wp-content/themes/themify-ultra/themify/js/main.js",
    "wp-content/themes/themify-ultra/themify/themify-builder/classes/class-themify-builder-import-export.php",
    "wp-content/themes/themify-ultra/readme.txt",
    "wp-content/themes/themify-ultra/changelog.txt",
    "wp-content/themes/themify-ultra/screenshot.png",
    "wp-content/plugins/revslider/revslider.php",
    "wp-content/plugins/revslider/readme.txt",
    "wp-content/plugins/revslider/changelog.txt",
    "wp-content/plugins/revslider/uninstall.php",
    "wp-content/plugins/revslider/admin/revslider-admin.class.php",
    "wp-content/plugins/contact-form-7/wp-contact-form-7.php",
    "wp-content/plugins/contact-form-7/readme.txt",
    "wp-content/plugins/add-to-any/addtoany.php",
    "wp-content/plugins/loginpress/loginpress.php",
    "wp-content/plugins/loginpress/readme.txt",
    "wp-content/plugins",
    "wp-content/themes",
    "wp-content/themes/themify-ultra",
    "wp-content/themes/themify-ultra/themify",
]
for p in paths:
    u = f"{BASE}/{p}"
    try:
        req = urllib.request.Request(u, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            status = r.status
            ctype = r.headers.get("Content-Type", "")
            last = r.headers.get("Last-Modified", "")
        challenge = b"One moment, please" in body[:5000] or b"Mohon tunggu" in body[:5000]
        if status == 200 and not challenge and body and not ctype.startswith("text/html"):
            dest = os.path.join(OUT, p.replace("/", "__"))
            open(dest, "wb").write(body)
        print(f"{status} {len(body):8d} {ctype[:30]:30s} last={last[:25]:25s} {'CHALLENGE' if challenge else ''} {p}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"ERR {type(e).__name__}:{getattr(e, 'code', '')} {p}", flush=True)
    time.sleep(0.7 + random.random())
