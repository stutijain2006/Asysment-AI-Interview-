"""A small, polite GitHub REST client: paced, stops before the rate limit, honours retry-after, and keeps a disk
cache of what it read so a rerun (or a test) reads the same results without the network, and the commit each
repository was read at (heads.json), so a rerun reads the same code.

Only what the scout needs is cached: repository fields from search, and commit ids by login. Commit author names
and e-mail addresses in API replies are dropped before anything is stored.
"""

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from .rules import API, PACE, SECONDARY_WAIT, STOP_AT_REMAINING

REPO_FIELDS = ("full_name", "html_url", "clone_url", "language", "size", "stargazers_count", "pushed_at", "fork",
               "archived", "default_branch", "description", "topics")


class Offline(RuntimeError):
    """A request that is not in the cache, with the network not allowed."""


class RateLimited(RuntimeError):
    """GitHub said stop (or the hour's requests are nearly used up)."""


def log(message):
    print(message, file=sys.stderr, flush=True)


def slim_repo(item):
    out = {k: item.get(k) for k in REPO_FIELDS}
    owner = item.get("owner") or {}
    out["owner"] = owner.get("login")
    out["owner_type"] = owner.get("type")
    return out


class GitHub:

    def __init__(self, cache_dir, token=None, offline=False, sleep=time.sleep, opener=None):
        self.cache_dir, self.token, self.offline = cache_dir, token, offline
        self.sleep = sleep
        self.opener = opener or urllib.request.urlopen
        self.last = {"search": 0.0, "core": 0.0}
        self.requests = 0
        os.makedirs(cache_dir, exist_ok=True)
        # the commit each repository was read at, so a rerun reads the same code
        self.pins_path = os.path.join(cache_dir, "heads.json")
        self.pins = {}
        if os.path.isfile(self.pins_path):
            with open(self.pins_path, encoding="utf-8") as f:
                self.pins = json.load(f)

    def pin(self, full_name, sha):
        if self.pins.get(full_name) != sha:
            self.pins[full_name] = sha
            with open(self.pins_path, "w", encoding="utf-8") as f:
                json.dump(self.pins, f, indent=1, sort_keys=True)

    def _cache_path(self, url):
        return os.path.join(self.cache_dir, hashlib.sha256(url.encode()).hexdigest()[:24] + ".json")

    def _fetch(self, url, kind):
        if self.offline:
            raise Offline("not in the cache: %s" % url)
        wait = PACE[kind][1 if self.token else 0] - (time.time() - self.last[kind])
        if wait > 0:
            self.sleep(wait)
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "interview-scout"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        for attempt in range(2):
            self.last[kind] = time.time()
            self.requests += 1
            try:
                with self.opener(urllib.request.Request(url, headers=headers), timeout=30) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                    remaining = resp.headers.get("x-ratelimit-remaining")
                    if remaining is not None and int(remaining) <= STOP_AT_REMAINING:
                        self.stop_reason = "only %s requests left until %s" % (
                            remaining, resp.headers.get("x-ratelimit-reset"))
                    return body
            except urllib.error.HTTPError as exc:
                retry = exc.headers.get("retry-after") if exc.headers else None
                remaining = exc.headers.get("x-ratelimit-remaining") if exc.headers else None
                if exc.code in (403, 429) and attempt == 0 and remaining != "0":
                    wait = int(retry) if retry else SECONDARY_WAIT    # secondary limit: at least a minute
                    if wait <= 120:
                        log("github: rate limited, waiting %d s once" % wait)
                        self.sleep(wait)
                        continue
                if exc.code in (403, 429):
                    raise RateLimited("GitHub refused (%d): rate limit; try again later or set GITHUB_TOKEN"
                                      % exc.code) from None
                raise
        raise RateLimited("GitHub refused twice")

    def get(self, path, params, kind="core", keep=lambda body: body):
        """The reply to GET path?params after keep(): from the cache, else from GitHub (then cached)."""
        if getattr(self, "stop_reason", None):
            raise RateLimited(self.stop_reason)
        url = API + path + "?" + urllib.parse.urlencode(sorted(params.items()))
        cached = self._cache_path(url)
        if os.path.isfile(cached):
            with open(cached, encoding="utf-8") as f:
                return json.load(f)["data"]
        data = keep(self._fetch(url, kind))
        with open(cached, "w", encoding="utf-8") as f:
            json.dump({"url": url, "data": data}, f, indent=1, sort_keys=True)
        return data

    def search_repos(self, query, per_page):
        return self.get("/search/repositories", {"q": query, "per_page": per_page, "sort": "updated"}, "search",
                        keep=lambda b: [slim_repo(i) for i in b.get("items", [])])

    def commits_by(self, full_name, login, pages):
        """Commit ids of the account in a repository (GitHub matches the login, not an e-mail)."""
        shas = []
        for page in range(1, pages + 1):
            got = self.get("/repos/%s/commits" % full_name, {"author": login, "per_page": 100, "page": page},
                           keep=lambda b: [c["sha"] for c in b if isinstance(c, dict) and "sha" in c])
            shas += got
            if len(got) < 100:
                break
        return shas
