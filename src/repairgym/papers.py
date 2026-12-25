"""Draw a uniform random sample of cs.LG / cs.CL papers from a submission-date window."""

import random
import re
import xml.etree.ElementTree as ET
from datetime import date

import httpx

from repairgym.http import RateLimiter, request

API = "https://export.arxiv.org/api/query"
ATOM = {"a": "http://www.w3.org/2005/Atom", "os": "http://a9.com/-/spec/opensearch/1.1/"}
PAGE_SIZE = 200
# arXiv asks API clients for at most one request every three seconds.
LIMITER = RateLimiter(per_second=1 / 3)


def parse_feed(xml: str) -> tuple[int, list[dict]]:
    """Return the total number of matches and the papers on this page."""
    root = ET.fromstring(xml)
    total = int(root.findtext("os:totalResults", default="0", namespaces=ATOM))
    papers = []
    for entry in root.findall("a:entry", ATOM):
        identifier = entry.findtext("a:id", namespaces=ATOM).rsplit("/abs/", 1)[-1]
        papers.append(
            {
                "arxiv_id": re.sub(r"v\d+$", "", identifier),
                "title": " ".join(entry.findtext("a:title", namespaces=ATOM).split()),
                "abstract": " ".join(entry.findtext("a:summary", namespaces=ATOM).split()),
                "comment": " ".join(
                    entry.findtext(
                        "{http://arxiv.org/schemas/atom}comment", default="", namespaces=ATOM
                    ).split()
                ),
                "published": entry.findtext("a:published", namespaces=ATOM),
            }
        )
    return total, papers


def fetch_window(start: date, end: date, client: httpx.Client) -> list[dict]:
    query = f"(cat:cs.LG OR cat:cs.CL) AND submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
    papers: dict[str, dict] = {}
    offset, total, empty_pages = 0, None, 0
    while total is None or offset < total:
        response = request(
            client,
            "GET",
            API,
            limiter=LIMITER,
            params={
                "search_query": query,
                "start": offset,
                "max_results": PAGE_SIZE,
                "sortBy": "submittedDate",
                "sortOrder": "ascending",
            },
        )
        response.raise_for_status()
        total, page = parse_feed(response.text)
        if not page and offset < total:
            # The API occasionally returns an empty page in the middle of a result set.
            empty_pages += 1
            if empty_pages > 5:
                raise RuntimeError(f"arXiv kept returning an empty page at offset {offset}")
            continue
        empty_pages = 0
        papers.update({paper["arxiv_id"]: paper for paper in page})
        offset += PAGE_SIZE
    return list(papers.values())


def sample(papers: list[dict], count: int, seed: int) -> list[dict]:
    ordered = sorted(papers, key=lambda paper: paper["arxiv_id"])
    return random.Random(seed).sample(ordered, min(count, len(ordered)))
