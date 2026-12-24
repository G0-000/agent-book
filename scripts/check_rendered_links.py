#!/usr/bin/env python3
"""Check local links and fragments in rendered VitePress HTML."""
from __future__ import annotations

import argparse
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit


class PageIndex(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: set[str] = set()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        anchor = values.get("id") or (values.get("name") if tag == "a" else None)
        if anchor:
            self.anchors.add(anchor)
        if tag == "a" and values.get("href") is not None:
            self.links.append(values["href"] or "")


def _route_for_html(dist: Path, html_file: Path) -> str:
    rel = html_file.relative_to(dist).as_posix()
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel.removesuffix(".html")


def _route_file(dist: Path, route: str) -> Path | None:
    path = unquote(route).lstrip("/")
    if not path:
        candidates = [dist / "index.html"]
    elif path.endswith("/"):
        candidates = [dist / path / "index.html"]
    else:
        # Prefer literal static files; VitePress clean URLs may end in dotted
        # names such as 学习卡-02.1, where the HTML file carries a .html suffix.
        candidates = [dist / path, dist / (path + ".html"), dist / path / "index.html"]
    for candidate in candidates:
        resolved = candidate.resolve()
        try:
            resolved.relative_to(dist)
        except ValueError:
            continue
        if resolved.is_file():
            return resolved
    return None


def check_rendered_links(
    dist: Path, *, base: str = "/agent-book/", scope: str | None = None
) -> tuple[int, list[str]]:
    dist = dist.resolve()
    base = "/" + base.strip("/") + "/" if base.strip("/") else "/"
    pages = sorted(dist.rglob("*.html"))
    if not pages:
        return 0, [f"no rendered HTML files under {dist}"]
    errors: list[str] = []
    checked = 0
    route_by_file = {page: _route_for_html(dist, page) for page in pages}
    if scope:
        wanted = "/" + scope.strip("/") + "/"
        sources = [page for page in pages if route_by_file[page].startswith(wanted)]
    else:
        sources = pages
    parsed_pages: dict[Path, PageIndex] = {}
    for page in pages:
        parser = PageIndex()
        try:
            parser.feed(page.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            errors.append(f"rendered HTML could not be parsed: {page.relative_to(dist)} ({exc})")
            continue
        parsed_pages[page.resolve()] = parser

    for source in sources:
        parser = parsed_pages[source]
        source_route = route_by_file[source]
        for href in parser.links:
            parts = urlsplit(href)
            if parts.scheme or parts.netloc:
                continue
            absolute = urlsplit(urljoin("https://site.invalid" + base + source_route.lstrip("/"), href))
            path = unquote(absolute.path)
            if path.startswith(base):
                route = "/" + path[len(base):]
            elif path == base.rstrip("/"):
                route = "/"
            else:
                errors.append(f"{source.relative_to(dist)}: local path is outside site base: {href}")
                continue
            target = _route_file(dist, route)
            checked += 1
            if target is None:
                errors.append(f"{source.relative_to(dist)}: missing local target: {href}")
                continue
            fragment = unquote(absolute.fragment)
            if not fragment:
                continue
            if target.suffix.lower() != ".html":
                errors.append(f"{source.relative_to(dist)}: fragment on non-HTML target: {href}")
                continue
            target_parser = parsed_pages.get(target)
            if target_parser is None:
                target_parser = PageIndex()
                try:
                    target_parser.feed(target.read_text(encoding="utf-8", errors="replace"))
                except OSError as exc:
                    errors.append(
                        f"{source.relative_to(dist)}: target HTML could not be parsed: {href} ({exc})"
                    )
                    continue
                parsed_pages[target.resolve()] = target_parser
            if fragment not in target_parser.anchors:
                errors.append(f"{source.relative_to(dist)}: missing fragment #{fragment} in {target.relative_to(dist)} (from {href})")
    return checked, errors


def self_test() -> None:
    """Prove a missing cross-page fragment is surfaced as an error."""
    import tempfile

    with tempfile.TemporaryDirectory() as temp:
        dist = Path(temp)
        (dist / "a").mkdir()
        (dist / "b").mkdir()
        (dist / "a" / "index.html").write_text('<a href="../b/#missing">go</a>', encoding="utf-8")
        (dist / "b" / "index.html").write_text('<h1 id="present">target</h1>', encoding="utf-8")
        checked, errors = check_rendered_links(dist, base="/")
        if checked != 1 or not any("missing fragment #missing" in error for error in errors):
            raise SystemExit(f"self-test failed: checked={checked}, errors={errors}")
    print("self-test passed: nonexistent cross-page anchor is rejected")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, default=Path(".vitepress/dist"))
    parser.add_argument("--base", default="/agent-book/")
    parser.add_argument("--scope", help="Only check links originating in this rendered page subtree")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    checked, errors = check_rendered_links(args.dist, base=args.base, scope=args.scope)
    source_note = f" (source scope: {args.scope})" if args.scope else ""
    print(f"checked {checked} local rendered links in {args.dist}{source_note}")
    for error in errors:
        print("ERROR:", error)
    print(f"result: {'FAIL' if errors else 'PASS'} ({len(errors)} errors)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
