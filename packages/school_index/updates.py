"""Discover public MDE result files; use the existing import validation."""
from html.parser import HTMLParser
from pathlib import PurePosixPath
import re
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError

from sqlalchemy import select
from database.models import SchoolIndexImport
from packages.school_index.service import MAX_FILE_BYTES, preview_import, apply_import

SOURCE_PAGE = "https://www.michigan.gov/mde/services/school-performance-supports/accountability/historical-school-accountability-results-and-data"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.href = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.href: self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join(self.label)))
            self.href = None


def official_url(url, workbook=False):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "www.michigan.gov" or parsed.port not in (None, 443) or parsed.username or parsed.password:
        raise ValueError("Only the official public MDE download is supported")
    if workbook and (not parsed.path.lower().endswith('.xlsx') or '/accountability/index/' not in parsed.path.lower()):
        raise ValueError("Only public School Index result workbooks are supported")
    return url


def fetch(url, limit):
    official_url(url)
    try:
        with urlopen(Request(url, headers={"User-Agent": "Benchmark School Index updater"}), timeout=20) as response:
            official_url(response.url)
            data = response.read(limit + 1)
    except (URLError, OSError) as error:
        raise ValueError("Could not reach MDE. Check your internet connection or upload the workbook manually.") from error
    if len(data) > limit:
        raise ValueError("The official download exceeds the supported size. Use manual import after reviewing the file.")
    return data


def discover():
    parser = Links()
    parser.feed(fetch(SOURCE_PAGE, 2 * 1024 * 1024).decode('utf-8', errors='replace'))
    found = {}
    for href, label in parser.links:
        match = re.search(r'(20\d{2})\s*[-–]\s*(\d{2})\s+School Index Results File', label, re.I)
        if not match: continue
        try:
            url = official_url(urljoin(SOURCE_PAGE, href), workbook=True)
        except ValueError:
            continue
        year = f'{match[1]}-{match[2]}'
        found[url] = {"school_year": year, "source_url": url, "filename": PurePosixPath(urlparse(url).path).name}
    if not found:
        raise ValueError("No supported result links were found on MDE's page. Manual workbook upload remains available.")
    return sorted(found.values(), key=lambda r: r['school_year'], reverse=True)


def preview_update(session, source_url):
    official_url(source_url, workbook=True)
    candidate = next((r for r in discover() if r['source_url'] == source_url), None)
    if candidate is None: raise ValueError("This file is no longer listed on the official MDE page. Check for updates again.")
    content = fetch(source_url, MAX_FILE_BYTES)
    preview = preview_import(session, content, candidate['filename'])
    if preview['school_year'] != candidate['school_year']:
        raise ValueError("The workbook's year does not match MDE's listing. Use manual review.")
    existing_year = session.scalar(select(SchoolIndexImport).where(SchoolIndexImport.school_year == candidate['school_year'], SchoolIndexImport.removed_at.is_(None)))
    return {**preview, "source_url": source_url, "update_type": "already_imported" if preview['already_imported'] else "revised" if existing_year else "new"}, content


def apply_update(session, source_url, checksum, archive_root):
    preview, content = preview_update(session, source_url)
    return apply_import(session, content, preview['filename'], checksum, archive_root, source_url=source_url)
