"""
Prints a short outline of the saved Saturday Walkers Club pages, so the
extraction script can be written to fit their layout. Text is cut short:
this output appears in a public log, so it must not reproduce the pages.
"""

from pathlib import Path

from bs4 import BeautifulSoup

CACHE = Path("cache/swc")


def outline(el, depth=0, max_depth=5):
    if depth > max_depth:
        return
    for child in el.find_all(True, recursive=False):
        own = " ".join(t.strip() for t in child.find_all(string=True, recursive=False)).strip()
        attrs = " ".join(f"{k}={v}" for k, v in child.attrs.items()
                         if k in ("class", "id", "href") or k.startswith("data-"))
        print("  " * depth + f"<{child.name} {attrs[:100]}> {own[:40]!r}")
        outline(child, depth + 1, max_depth)


def main():
    soup = BeautifulSoup((CACHE / "walk_list.html").read_text(encoding="utf-8"), "html.parser")
    links = [a for a in soup.find_all("a", href=True) if "/walk/" in a["href"]
             and not a["href"].rstrip("/").endswith("/walk")]
    print(f"=== LIST PAGE: {len(links)} walk links; first 3 entries ===")
    for a in links[:3]:
        row = a.find_parent(["tr", "li", "article"]) or a.parent
        print(f"--- <{row.name} class={row.get('class')}>")
        outline(row)

    for page in sorted((CACHE / "walks").glob("*.html"))[:3]:
        soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
        print(f"\n=== WALK PAGE: {page.stem} ===")
        for row in soup.find_all(["tr", "dt"])[:25]:
            print(f"<{row.name}>", " | ".join(row.stripped_strings)[:90])


if __name__ == "__main__":
    main()
