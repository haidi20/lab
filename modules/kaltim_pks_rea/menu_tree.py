import re
import sys
from html.parser import HTMLParser


class Menu(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_nav = 0
        self.ul = 0
        self.out = []
        self.current_href = None
        self.text = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "nav" and a.get("id") == "main-nav-wrap":
            self.in_nav = 1
        elif self.in_nav and tag == "ul":
            self.ul += 1
        elif self.in_nav and tag == "a":
            self.current_href = a.get("href")
            self.text = []

    def handle_endtag(self, tag):
        if tag == "nav" and self.in_nav:
            self.in_nav = 0
        elif self.in_nav and tag == "ul" and self.ul:
            self.ul -= 1
        elif self.in_nav and tag == "a" and self.current_href is not None:
            label = re.sub(r"\s+", " ", "".join(self.text)).strip()
            self.out.append((self.ul, label, self.current_href))
            self.current_href = None

    def handle_data(self, data):
        if self.current_href is not None:
            self.text.append(data)


m = Menu()
m.feed(open(sys.argv[1], encoding="utf-8", errors="replace").read())
for depth, label, href in m.out:
    print("  " * (depth - 1) + f"{'- ' if depth > 1 else ''}{label}  ->  {href}")
