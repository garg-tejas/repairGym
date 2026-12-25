"""Find each paper's code repository and check that it really belongs to the paper."""

import re

import httpx

from repairgym.exa import Exa
from repairgym.http import request

GITHUB_LINK = re.compile(r"github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)", re.IGNORECASE)
NOT_OWNERS = {"topics", "collections", "sponsors", "orgs", "features", "apps", "marketplace"}
README_NAMES = ("README.md", "README.rst", "readme.md", "Readme.md", "README")
# A project's own title or arXiv link sits near the top; citations of other work sit further down.
HEAD_CHARS = 5000
MAX_OTHER_PAPERS = 8
AGGREGATOR = re.compile(r"awesome|daily|paper-?list|reading-?list|arxiv", re.IGNORECASE)
NOT_OFFICIAL = re.compile(r"\bunofficial\b|\b(re-?implementation|replication) of\b", re.IGNORECASE)
# Applied to search results only, where nothing else says the authors stand behind the repository.
REIMPLEMENTERS = {"lucidrains", "kyegomez", "camenduru"}
REPRODUCTION = re.compile(r"replicat|re-?implement|reproduc", re.IGNORECASE)
IMPLEMENTATION_OF = re.compile(r"\bimplementation of\b", re.IGNORECASE)
OWNERSHIP = re.compile(r"\b(official|our|we)\b", re.IGNORECASE)


def looks_third_party(repo_url: str, readme_head: str) -> bool:
    owner, name = repo_url.split("/")[-2:]
    return (
        owner.lower() in REIMPLEMENTERS
        or bool(REPRODUCTION.search(name))
        or bool(IMPLEMENTATION_OF.search(readme_head) and not OWNERSHIP.search(readme_head))
    )


def github_links(text: str) -> list[str]:
    """Repository roots mentioned in the text, in order of first appearance."""
    links = {}
    for owner, repo in GITHUB_LINK.findall(text):
        repo = repo.rstrip(".").removesuffix(".git")
        if owner.lower() not in NOT_OWNERS and repo:
            url = f"https://github.com/{owner}/{repo}"
            links.setdefault(url.lower(), url)
    return list(links.values())


def normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"<[^<>]*>", " ", text).lower()))


def title_phrases(title: str) -> list[str]:
    """The title, and its subtitle if that is long enough not to occur by chance."""
    phrases = [(title, 4), (title.partition(":")[2], 6)]
    return [normalize(text) for text, words in phrases if len(normalize(text).split()) >= words]


def carries_method_name(title: str, repo_name: str, readme_head: str) -> bool:
    """Whether the "Name" of a "Name: ..." title is in both the repository name and the README."""
    name, colon, _ = title.partition(":")
    name = normalize(name).replace(" ", "")
    return (
        bool(colon)
        and len(name) >= 4
        and name in normalize(repo_name).replace(" ", "")
        and name in normalize(readme_head).replace(" ", "")
    )


def verify(paper: dict, repo_url: str, readme: str, author_link: bool = False) -> str | None:
    """Return how the README ties the repository to the paper, or None if it does not.

    A link given by the authors also counts if it carries the method name from the title.
    """
    name = repo_url.rsplit("/", 1)[-1]
    head = readme[:HEAD_CHARS]
    if AGGREGATOR.search(name) or NOT_OFFICIAL.search(head):
        return None
    if not author_link and looks_third_party(repo_url, head):
        return None
    arxiv_id = paper["arxiv_id"]
    other_ids = set(re.findall(r"(?<![\d.])\d{4}\.\d{4,5}(?!\d)", readme)) - {arxiv_id}
    if len(other_ids) > MAX_OTHER_PAPERS:
        return None
    if re.search(rf"(?<![\d.]){re.escape(arxiv_id)}(?!\d)", head):
        return "arxiv_id"
    text = f" {normalize(head)} "
    if any(f" {phrase} " in text for phrase in title_phrases(paper["title"])):
        return "title"
    if author_link and carries_method_name(paper["title"], name, head):
        return "method_name"
    return None


def fetch_readme(repo_url: str, client: httpx.Client) -> str | None:
    """The README on the default branch, or None if the repository has none or is not public."""
    path = repo_url.removeprefix("https://github.com/")
    for name in README_NAMES:
        response = request(client, "GET", f"https://raw.githubusercontent.com/{path}/HEAD/{name}")
        if response.status_code == 200:
            return response.text
        if response.status_code != 404:
            response.raise_for_status()
    return None


def resolve(paper: dict, exa: Exa, client: httpx.Client) -> dict:
    """Try links given by the authors first, then an Exa search over GitHub."""
    tried: list[str] = []

    def first_verified(urls: list[str], source: str) -> dict | None:
        for url in urls:
            if url.lower() in {seen.lower() for seen in tried}:
                continue
            tried.append(url)
            readme = fetch_readme(url, client)
            how = verify(paper, url, readme, source == "abstract") if readme else None
            if how:
                return {"repo_url": url, "source": source, "verified_by": how}
        return None

    linked = github_links(f"{paper['abstract']} {paper['comment']}")
    found = first_verified(linked, "abstract")
    if not found:
        results = exa.search(
            f"official code repository for the paper: {paper['title']}",
            includeDomains=["github.com"],
        )
        found = first_verified(github_links(" ".join(r["url"] for r in results)), "search")
    return {
        "arxiv_id": paper["arxiv_id"],
        "repo_url": None,
        "source": None,
        "verified_by": None,
        "linked": bool(linked),
        "rejected": [url for url in tried if not found or url != found["repo_url"]],
        **(found or {}),
    }
