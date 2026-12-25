from datetime import date

import httpx
import pytest

from repairgym import exa, http, papers, repos

PAPER = {
    "arxiv_id": "2610.01234",
    "title": "MethodNet: Sparse Attention for Very Long Documents",
    "abstract": "Code at https://github.com/lab/methodnet.",
    "comment": "",
}
REPO = "https://github.com/lab/methodnet"
ACCOUNT_LIMITER = exa.LIMITER


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    for module in (exa, papers):
        monkeypatch.setattr(module, "LIMITER", http.RateLimiter(1e9))


def test_github_links_are_reduced_to_repository_roots():
    text = (
        "See (https://github.com/Lab/Repo.git), github.com/lab/repo/tree/main "
        "and https://github.com/topics/nlp and https://github.com/a/b."
    )
    assert repos.github_links(text) == ["https://github.com/Lab/Repo", "https://github.com/a/b"]


@pytest.mark.parametrize(
    "readme, how",
    [
        ("Paper: arXiv:2610.01234v2", "arxiv_id"),
        ("# MethodNet: Sparse<br>Attention for Very Long Documents", "title"),
        ("# Attention for documents", None),
        ("Paper 12610.012345 is unrelated", None),
        ("x" * repos.HEAD_CHARS + " arXiv:2610.01234", None),
        ("Unofficial code for arXiv:2610.01234", None),
        ("arXiv:2610.01234 " + " ".join(f"2501.{n:05}" for n in range(9)), None),
    ],
)
def test_the_readme_must_name_the_paper(readme, how):
    assert repos.verify(PAPER, REPO, readme) == how


def test_a_long_subtitle_identifies_the_paper():
    paper = PAPER | {"title": "Ours: A Very Long Subtitle About One Specific Thing"}
    assert repos.verify(paper, REPO, "A very long subtitle about one specific thing") == "title"


def test_the_method_name_counts_only_for_links_the_authors_gave():
    readme = "# MethodNet\nTraining code."
    assert repos.verify(PAPER, REPO, readme, author_link=True) == "method_name"
    assert repos.verify(PAPER, REPO, readme) is None
    assert repos.verify(PAPER, "https://github.com/lab/other", readme, author_link=True) is None


def test_paper_lists_are_rejected_even_when_they_name_the_paper():
    assert repos.verify(PAPER, "https://github.com/x/awesome-attention", "2610.01234") is None


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_resolve_uses_search_when_the_author_link_does_not_verify():
    searches = []

    def handler(request):
        if request.url.host == "api.exa.ai":
            searches.append(request)
            results = [{"url": "https://github.com/real/code/blob/main/README.md"}]
            return httpx.Response(200, json={"results": results})
        if request.url.path == "/real/code/HEAD/README.md":
            return httpx.Response(200, text="arXiv 2610.01234")
        if request.url.path.startswith("/lab/methodnet"):
            return httpx.Response(200, text="A library we build on.")
        return httpx.Response(404)

    found = repos.resolve(PAPER, exa.Exa("key", client(handler)), client(handler))
    assert found["repo_url"] == "https://github.com/real/code"
    assert (found["source"], found["verified_by"]) == ("search", "arxiv_id")
    assert found["rejected"] == [REPO] and len(searches) == 1


def test_resolve_does_not_search_when_the_author_link_verifies():
    def handler(request):
        assert request.url.host == "raw.githubusercontent.com"
        return httpx.Response(200, text="arXiv 2610.01234")

    found = repos.resolve(PAPER, exa.Exa("key", client(handler)), client(handler))
    assert (found["repo_url"], found["source"]) == (REPO, "abstract")


def test_rate_limiter_spaces_requests():
    now, waits = [100.0], []
    limiter = http.RateLimiter(8, clock=lambda: now[0], sleep=waits.append)
    for _ in range(3):
        limiter.wait()
    assert waits == [0.125, 0.25]


def test_every_exa_client_waits_on_one_limiter_under_the_account_limit(monkeypatch):
    assert 1 / ACCOUNT_LIMITER.interval < 10
    waits = []
    monkeypatch.setattr(exa.LIMITER, "wait", lambda: waits.append(1))
    ok = client(lambda request: httpx.Response(200, json={"results": []}))
    for _ in range(2):
        exa.Exa("key", ok).search("q")
    assert len(waits) == 2


def test_requests_back_off_on_rate_limits():
    replies = [httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(503)]
    waits = []

    def handler(request):
        return replies.pop(0) if replies else httpx.Response(200)

    response = http.request(client(handler), "GET", "https://x.test", sleep=waits.append)
    assert response.status_code == 200 and waits == [7.0, 2]


ENTRY = """<entry><id>http://arxiv.org/abs/{id}v2</id><title>A
  title</title><summary>Text</summary><published>2026-10-01T00:00:00Z</published></entry>"""


def test_the_whole_window_is_paged_through(monkeypatch):
    monkeypatch.setattr(papers, "PAGE_SIZE", 2)
    ids = ["2610.00001", "2610.00002", "2610.00003"]

    def handler(request):
        start = int(request.url.params["start"])
        entries = "".join(ENTRY.format(id=i) for i in ids[start : start + 2])
        return httpx.Response(
            200,
            text='<feed xmlns="http://www.w3.org/2005/Atom" '
            'xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">'
            f"<opensearch:totalResults>3</opensearch:totalResults>{entries}</feed>",
        )

    found = papers.fetch_window(date(2026, 10, 1), date(2026, 10, 2), client(handler))
    assert [p["arxiv_id"] for p in found] == ids
    assert found[0]["title"] == "A title"
    assert papers.sample(found, 2, seed=1) == papers.sample(found[::-1], 2, seed=1)


def test_the_most_upvoted_papers_are_taken_across_all_pages():
    def entry(arxiv_id, upvotes):
        return {"paper": {"id": arxiv_id, "upvotes": upvotes}}

    def handler(request):
        if "p=1" in str(request.url):
            return httpx.Response(200, json=[entry("c", 9)])
        next_page = '<https://huggingface.co/api/daily_papers?month=2023-05&p=1>; rel="next"'
        page = [entry("a", 1), entry("b", 5)]
        return httpx.Response(200, json=page, headers={"link": next_page})

    assert papers.top_upvoted("2023-05", 2, client(handler)) == [("c", 9), ("b", 5)]


@pytest.mark.parametrize(
    "url, readme",
    [
        ("https://github.com/lucidrains/methodnet", "arXiv:2610.01234"),
        ("https://github.com/x/methodnet-replication", "arXiv:2610.01234"),
        (REPO, "Implementation of MethodNet (arXiv:2610.01234) in PyTorch"),
    ],
)
def test_search_results_that_look_third_party_need_an_author_link(url, readme):
    assert repos.verify(PAPER, url, readme) is None
    assert repos.verify(PAPER, url, readme, author_link=True) == "arxiv_id"
