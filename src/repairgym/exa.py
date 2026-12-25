"""Exa search. One rate limiter is shared by every client and thread in the process."""

import os

import httpx

from repairgym.http import RateLimiter, request

# The account limit is 10 requests per second.
LIMITER = RateLimiter(per_second=8)


class Exa:
    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None):
        self.api_key = api_key or os.environ["EXA_API_KEY"]
        self.client = client or httpx.Client(timeout=60)

    def search(self, query: str, num_results: int = 5, **options) -> list[dict]:
        response = request(
            self.client,
            "POST",
            "https://api.exa.ai/search",
            limiter=LIMITER,
            headers={"x-api-key": self.api_key},
            json={"query": query, "numResults": num_results, **options},
        )
        response.raise_for_status()
        return response.json()["results"]
