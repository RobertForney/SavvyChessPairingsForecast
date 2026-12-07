"""Public King Registration event/entry-list pages, without browser execution."""
from __future__ import annotations

from html.parser import HTMLParser
from http.client import HTTPException
import re
from urllib.parse import urljoin, urlsplit

from .importers import ImportError

HOSTS = {"kingregistration.com", "www.kingregistration.com"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


def is_kingregistration_url(url):
    if not isinstance(url, str):
        return False
    parts = urlsplit(url)
    return parts.hostname in HOSTS and bool(re.fullmatch(r"/(?:event|entrylist)/[A-Za-z0-9_-]+/?", parts.path))


class _EventPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.description = []
        self.title = []
        self._description_depth = 0
        self._heading = False
        self._heading_seen = False
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if self._skip_depth:
            if tag not in VOID_TAGS:
                self._skip_depth += 1
            return
        hidden = tag in {"script", "style", "noscript"} or "hidden" in values or values.get("aria-hidden") == "true"
        hidden |= bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", values.get("style", ""), re.I))
        if hidden:
            self._skip_depth = 0 if tag in VOID_TAGS else 1
            return
        if values.get("id") == "eventdescription":
            self._description_depth = 1
        elif self._description_depth and tag not in VOID_TAGS:
            self._description_depth += 1
        if tag == "h2" and not self._heading_seen:
            self._heading = True
            self._heading_seen = True
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if self._skip_depth:
            self._skip_depth -= 1
            return
        if self._description_depth:
            self._description_depth -= 1
        if tag == "h2":
            self._heading = False

    def handle_data(self, text):
        if self._skip_depth:
            return
        if self._description_depth:
            self.description.append(text)
        if self._heading:
            self.title.append(text)


def _linked_page(parser, url, kind):
    slug = urlsplit(url).path.strip("/").split("/")[-1]
    candidates = set()
    for link in parser.links:
        absolute = urljoin(url, link)
        parts = urlsplit(absolute)
        if parts.scheme == "https" and parts.hostname in HOSTS and not parts.username and not parts.password and parts.port in {None, 443}:
            if parts.path.rstrip("/") == f"/{kind}/{slug}":
                candidates.add(absolute)
    if len(candidates) != 1:
        raise ImportError(f"The King Registration page does not expose one matching public {kind} link. Open the event's Entry List and use its URL.")
    return next(iter(candidates))


def _announced_setup(description):
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "eleven": 11, "twelve": 12, "thirteen": 13}
    matches = re.findall(r"\b(\d{1,2}|" + "|".join(words) + r")\s+rounds\b", description, re.I)
    counts = {int(value) if value.isdecimal() else words[value.lower()] for value in matches}
    setup = {}
    if len(counts) == 1 and 1 <= next(iter(counts)) <= 50:
        setup["rounds"] = next(iter(counts))
    merge = {int(value) for value in re.findall(r"\bmerge(?:d)?\s+(?:(?:for|at|in)\s+)?round\s+(\d{1,2})\b", description, re.I)}
    if len(merge) == 1 and 1 <= next(iter(merge)) <= setup.get("rounds", 99) + 1:
        setup.update(schedulePolicy="merge", mergeRound=next(iter(merge)))
    if re.search(r"\b(?:USCF|US\s+Chess)\b", description, re.I) and re.search(r"\bSwiss\b", description, re.I) and not re.search(r"\bFIDE\b", description, re.I):
        setup["profile"] = "us-chess"
    return setup


def fetch_kingregistration(url, *, section=None, report_type=None, downloader=None):
    """Follow only the publisher's visible same-event entry-list link."""
    from .feeds import parse_feed_bytes
    from .sources import fetch_source
    if not is_kingregistration_url(url):
        raise ImportError("Use a public King Registration event or entry-list URL.")
    if report_type not in {None, "auto", "registration"}:
        raise ImportError("King Registration event/entry-list pages contain registrations. Use the organizer's published pairings URL for game assignments.")
    download = downloader or fetch_source
    data, resolved, content_type, cached = download(url, allow_public=True, max_age=30)
    if not is_kingregistration_url(resolved):
        raise ImportError("The registration URL redirected away from its supported public event page.")
    parser = _EventPage()
    parser.feed(data.decode("utf-8-sig", errors="replace"))
    event_page = parser
    event_url = resolved
    if urlsplit(resolved).path.startswith("/event/"):
        entry_url = _linked_page(parser, resolved, "entrylist")
        expected_entry_path = urlsplit(entry_url).path.rstrip("/")
        entry_data, entry_url, content_type, entry_cached = download(entry_url, allow_public=True, max_age=30)
        if urlsplit(entry_url).path.rstrip("/") != expected_entry_path:
            raise ImportError("The entry-list redirect changed the event identity. Review the publisher URL.")
        cached = cached and entry_cached
    else:
        entry_data, entry_url = data, resolved
        # Event context is optional for a direct entry-list URL. Unsupported or
        # unavailable context must not prevent importing its public roster.
        try:
            event_url = _linked_page(parser, resolved, "event")
            expected_event_path = urlsplit(event_url).path.rstrip("/")
            event_data, event_url, _, _ = download(event_url, allow_public=True, max_age=30)
            if not is_kingregistration_url(event_url) or urlsplit(event_url).path.rstrip("/") != expected_event_path:
                raise ImportError("The event context redirected away from King Registration.")
            event_page = _EventPage()
            event_page.feed(event_data.decode("utf-8-sig", errors="replace"))
        except (ValueError, OSError, HTTPException):
            event_page = _EventPage()
    if not is_kingregistration_url(entry_url) or not urlsplit(entry_url).path.startswith("/entrylist/"):
        raise ImportError("The public entry-list link redirected to an unsupported page.")
    tournament = parse_feed_bytes(entry_data, "king-entrylist.html", section=section,
                                  source_url=entry_url, registration=True, provider="kingregistration")
    title = " ".join(event_page.title).strip()
    if title:
        tournament["name"] = title.removesuffix(" Entry List")
    announced = _announced_setup(" ".join(event_page.description))
    if announced.get("rounds"):
        tournament["rounds"] = announced["rounds"]
    if announced.get("schedulePolicy"):
        tournament.setdefault("sourceSettings", {}).update({key: announced[key] for key in ("schedulePolicy", "mergeRound")})
    tournament.setdefault("feed", {}).update(provider="kingregistration", reportType="registration",
                                             announcedSetup=announced, eventUrl=event_url,
                                             entryListUrl=entry_url)
    tournament["warnings"] = list(dict.fromkeys([*tournament.get("warnings", []),
        "Registration is published intent, not proof of attendance. Requested byes can differ from the director's final assignments."]))
    tournament.setdefault("provenance", {}).update(source=entry_url, requestedUrl=url, adapter="kingregistration-public-html-1")
    return {"tournament": tournament, "sourceUrl": entry_url, "contentType": content_type, "cached": cached}
