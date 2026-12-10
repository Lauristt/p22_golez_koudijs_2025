"""Validate rendered research navigation after custom site outputs have been copied."""

import posixpath
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

COMMON_LINKS = {
    "sector/index.html",
    "sector/index.html#forecast-evaluation",
    "sector/index.html#forecast-robustness",
    "sector/index.html#forecast-dynamics",
    "report/report.pdf",
    "review/replication/index.html",
    "quality/checks.html",
}
NAVIGATION = {
    "index.html": COMMON_LINKS
    | {
        "cb/notebooks/lauristt--p22_golez_koudijs_2025/data_tour.html",
        "site_release.json",
    },
    "project_overview.html": COMMON_LINKS,
}


class Page(HTMLParser):
    """Collect actual element IDs and links within the dedicated results navigation."""

    def __init__(self, data):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.links = []
        self.in_navigation = False
        self.navigation_count = 0
        self.feed(data.decode("utf-8"))

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            self.ids.add(attributes["id"])
        if tag == "nav" and attributes.get("id") == "research-results":
            self.in_navigation = True
            self.navigation_count += 1
        if self.in_navigation and tag == "a":
            self.links.append(attributes.get("href", ""))

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_navigation = False


def resolve_target(page, href):
    """Resolve portable site-relative links, rejecting same-page pseudo-paths."""
    parts = urlsplit(href)
    path = unquote(parts.path)
    if parts.scheme or parts.netloc or parts.query or not path or path.startswith("/"):
        raise ValueError(f"Invalid research navigation link on {page}: {href!r}")
    target = posixpath.normpath(posixpath.join(posixpath.dirname(page), path))
    if target == ".." or target.startswith("../") or "\\" in target:
        raise ValueError(f"Research navigation escapes the site: {href!r}")
    return target, unquote(parts.fragment)


def verify_navigation(read):
    """Require prominent links, readable targets and real fragment IDs on both pages."""
    for page, required in NAVIGATION.items():
        parsed = Page(read(page))
        if parsed.navigation_count != 1:
            raise ValueError(f"Missing or duplicate research navigation on {page}")
        destinations = set()
        for href in parsed.links:
            target, fragment = resolve_target(page, href)
            destinations.add(target + ("#" + fragment if fragment else ""))
            try:
                content = read(target)
            except (OSError, KeyError) as exc:
                raise ValueError(
                    f"Missing navigation target: {page} -> {href}"
                ) from exc
            if not content:
                raise ValueError(f"Empty navigation target: {page} -> {href}")
            if fragment and (
                not target.endswith(".html") or fragment not in Page(content).ids
            ):
                raise ValueError(f"Missing navigation fragment: {page} -> {href}")
        missing = required - destinations
        if missing:
            raise ValueError(f"Missing research links on {page}: {sorted(missing)}")
