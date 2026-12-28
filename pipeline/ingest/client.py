"""Polite HTTP: one shared client, rate-limited, with retries and backoff."""
import time

import httpx

from pipeline.config import OFFLINE, REQUESTS_PER_SECOND, USER_AGENT

_client = httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=30)
_last = 0.0


def get(url: str, *, tries: int = 5) -> httpx.Response:
    if OFFLINE:
        raise RuntimeError(f"offline run tried to fetch {url}")  # every caller should have used its saved copy
    global _last
    for attempt in range(tries):
        wait = _last + 1 / REQUESTS_PER_SECOND - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
        try:
            res = _client.get(url)
            if res.status_code == 200:
                return res
            if res.status_code == 404:
                res.raise_for_status()
        except httpx.HTTPStatusError:
            raise
        except httpx.HTTPError:
            pass
        time.sleep(2**attempt)
    raise RuntimeError(f"gave up on {url}")


STATS_PAGE = 100  # the NHL stats API (api.nhle.com/stats) returns at most 100 rows a request, whatever `limit` says


def season_exp(game_type: int, last: int, first: int | None = None, franchise: int | None = None) -> str:
    """A stats API filter in the only form the API accepts since December 2026 (it answers "Unsupported request" to
    anything else, e.g. "seasonId=20262027" or terms in another order): franchise first, then game type, then the
    season range as `seasonId<=last and seasonId>=first`, seasons written 20262027. One season: leave `first` out."""
    terms = [f"franchiseId={franchise}"] if franchise is not None else []
    return " and ".join(terms + [f"gameTypeId={game_type}", f"seasonId<={last}", f"seasonId>={first or last}"])


def stats_query(params: dict, sort: list[dict], start: int = 0, limit: int = STATS_PAGE) -> str:
    """The query string the API accepts: isAggregate and isGame always given, then start, limit, the sort as compact
    JSON (spaces are refused) and the filter, all %20-encoded."""
    import json
    from urllib.parse import quote, urlencode

    q = {"isAggregate": params.get("isAggregate", "false"), "isGame": params.get("isGame", "false"), "start": start,
         "limit": limit, "sort": json.dumps(sort, separators=(",", ":")), "cayenneExp": params["cayenneExp"]}
    return urlencode(q, quote_via=quote)


def stats_rows(url: str, params: dict, key: str) -> list[dict]:
    """Every row of an NHL stats API report, a page of 100 at a time. Since November 2026 the API ignores `limit=-1`
    and stops at 100 rows (this season's skater report had 784), so pages are walked with `start`, sorted on the
    report's own sort with `key` (playerId, teamId...) added last so the pages never overlap."""
    import json

    sort = json.loads(params["sort"]) if "sort" in params else []
    if not any(s.get("property") == key for s in sort):
        sort.append({"property": key, "direction": "ASC"})
    rows: list[dict] = []
    while True:
        body = get(f"{url}?{stats_query(params, sort, len(rows))}").json()
        page = body.get("data")
        if page is None:
            raise ValueError(f"no data in {url}: {body.get('message')}")
        rows += page
        total = body.get("total")
        if not page or len(page) < STATS_PAGE or (total is not None and len(rows) >= total):
            return rows
