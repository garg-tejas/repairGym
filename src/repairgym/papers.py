"""Choose the papers to audit: a random sample of a date window, or the most upvoted of a month."""

import random
import re
import xml.etree.ElementTree as ET
from datetime import date

import httpx

from repairgym.http import RateLimiter, request

API = "https://export.arxiv.org/api/query"
DAILY_PAPERS = "https://huggingface.co/api/daily_papers"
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


def fetch_ids(ids: list[str], client: httpx.Client) -> list[dict]:
    """arXiv records for the given identifiers, in the order asked. Unknown ones are left out."""
    found: dict[str, dict] = {}
    for start in range(0, len(ids), PAGE_SIZE):
        batch = ids[start : start + PAGE_SIZE]
        response = request(
            client,
            "GET",
            API,
            limiter=LIMITER,
            params={"id_list": ",".join(batch), "max_results": len(batch)},
        )
        response.raise_for_status()
        found.update({paper["arxiv_id"]: paper for paper in parse_feed(response.text)[1]})
    return [found[arxiv_id] for arxiv_id in ids if arxiv_id in found]


def top_upvoted(month: str, count: int, client: httpx.Client) -> list[tuple[str, int]]:
    """(arXiv id, upvotes) of the most upvoted Hugging Face Daily Papers of a "YYYY-MM" month."""
    url, params = DAILY_PAPERS, {"month": month, "limit": 100}
    upvotes: dict[str, int] = {}
    while url:
        response = request(client, "GET", url, params=params)
        response.raise_for_status()
        for entry in response.json():
            upvotes[entry["paper"]["id"]] = entry["paper"]["upvotes"]
        url, params = response.links.get("next", {}).get("url"), None
    return sorted(upvotes.items(), key=lambda item: (-item[1], item[0]))[:count]


def sample(papers: list[dict], count: int, seed: int) -> list[dict]:
    ordered = sorted(papers, key=lambda paper: paper["arxiv_id"])
    return random.Random(seed).sample(ordered, min(count, len(ordered)))
