"""Load and resilience check, restricted to this computer (loopback addresses)."""
import asyncio
import ipaddress
import socket
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

MAX_REQUESTS = 5000
MAX_CONCURRENCY = 100


def validate_target(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        url = "http://" + url
    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.scheme not in ("http", "https") or host not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Only localhost, 127.0.0.1 or [::1] targets are allowed.")
    if parsed.username or parsed.password or "\\" in url:
        raise ValueError("Credentials or backslashes are not allowed in the URL.")
    try:
        port = parsed.port or 80
    except ValueError as exc:
        raise ValueError("Invalid port number.") from exc
    try:
        for info in socket.getaddrinfo(host, port):
            if not ipaddress.ip_address(info[4][0]).is_loopback:
                raise ValueError(f"'{host}' does not resolve to this computer.")
    except socket.gaierror as exc:
        raise ValueError(f"Cannot resolve {host}: {exc}") from exc
    return url


@dataclass
class Stats:
    planned: int = 0
    latencies: list[float] = field(default_factory=list)
    statuses: Counter = field(default_factory=Counter)
    errors: Counter = field(default_factory=Counter)
    seconds: float = 0.0

    @property
    def done(self) -> int:
        return sum(self.statuses.values()) + sum(self.errors.values())

    @property
    def failures(self) -> int:
        return sum(self.errors.values()) + sum(n for code, n in self.statuses.items() if code >= 500)

    @property
    def failure_rate(self) -> float:
        return self.failures / self.done if self.done else 0.0

    @property
    def average(self) -> float:
        return sum(self.latencies) / len(self.latencies) if self.latencies else 0.0

    def percentile(self, p: float) -> float:
        if not self.latencies:
            return 0.0
        ordered = sorted(self.latencies)
        return ordered[min(len(ordered) - 1, max(0, round(p / 100 * len(ordered) + 0.5) - 1))]


async def _stage(client, url, total, concurrency, cancel, log) -> Stats:
    stats = Stats(planned=total)
    remaining = iter(range(total))
    step = max(1, total // 10)
    start = time.perf_counter()

    async def worker():
        for _ in remaining:
            if cancel.is_set():
                return
            began = time.perf_counter()
            try:
                async with client.stream("GET", url) as response:
                    async for _chunk in response.aiter_bytes():
                        pass
                    stats.statuses[response.status_code] += 1
                stats.latencies.append((time.perf_counter() - began) * 1000)
            except httpx.HTTPError as exc:
                stats.errors[type(exc).__name__] += 1
            if stats.done % step == 0 or stats.done == total:
                log(f"Request {stats.done}/{total} ({stats.done * 100 // total}% complete), "
                    f"Avg Latency: {stats.average:.0f}ms.", "info")

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    stats.seconds = time.perf_counter() - start
    return stats


def summarize(stats: Stats) -> list[str]:
    rps = stats.done / stats.seconds if stats.seconds else 0
    lines = [f"Completed {stats.done}/{stats.planned} requests in {stats.seconds:.2f}s ({rps:.0f} req/s).",
             f"Latency ms: avg {stats.average:.0f}, p50 {stats.percentile(50):.0f}, "
             f"p95 {stats.percentile(95):.0f}, p99 {stats.percentile(99):.0f}.",
             "Status codes: " + (", ".join(f"{k}×{v}" for k, v in sorted(stats.statuses.items())) or "none")]
    if stats.errors:
        lines.append("Errors: " + ", ".join(f"{k}×{v}" for k, v in stats.errors.items()))
    client_errors = sum(n for code, n in stats.statuses.items() if 400 <= code < 500)
    if client_errors:
        lines.append(f"{client_errors} response(s) were 4xx (429 means rate limiting is working; "
                     "otherwise check the URL).")
    return lines


def verdict(stats: Stats) -> str:
    if not stats.done:
        return "NO RESULT: nothing was sent."
    if stats.statuses and set(stats.statuses) <= {401, 403, 404, 405}:
        return "INCONCLUSIVE: every response was rejected; check the URL."
    if stats.failure_rate > 0.05:
        return f"BROKE: {stats.failure_rate:.0%} of requests failed."
    if stats.percentile(95) > 2000 or stats.failures:
        return f"STRAINED: p95 {stats.percentile(95):.0f}ms, {stats.failures} failure(s)."
    return "SURVIVED at this load."


async def _run(url, total, concurrency, ramp, cancel, log) -> str:
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    # trust_env=False ignores proxy variables; redirects are not followed off this machine.
    async with httpx.AsyncClient(timeout=10, limits=limits, follow_redirects=False,
                                 trust_env=False, verify=False) as client:
        try:
            first = await client.get(url)
        except httpx.HTTPError as exc:
            log(f"Cannot reach {url}: {type(exc).__name__}. Is your app running?", "error")
            return "NOT REACHABLE"
        log(f"Target is up (HTTP {first.status_code}).", "ok")
        if not ramp:
            stats = await _stage(client, url, total, concurrency, cancel, log)
        else:
            steps = sorted({c for c in (1, 5, 10, 25, 50, 75, 100) if c < concurrency} | {concurrency})
            per_step = max(1, total // len(steps))
            stats = Stats()
            for level in steps:
                if cancel.is_set():
                    break
                log(f"Ramp step: concurrency {level}, {max(per_step, level)} requests.", "info")
                stats = await _stage(client, url, max(per_step, level), level, cancel, log)
                log(f"Concurrency {level}: {verdict(stats)}", "info")
                if verdict(stats).startswith("BROKE") or stats.percentile(95) > 2000:
                    log(f"Breaking point found at concurrency {level}.", "warn")
                    break
        for line in summarize(stats):
            log(line, "info")
        result = "STOPPED by user." if cancel.is_set() else verdict(stats)
        try:
            after = await client.get(url)
            log(f"Recovery check: app answered HTTP {after.status_code} after the test.",
                "ok" if after.status_code < 500 else "warn")
        except httpx.HTTPError as exc:
            log(f"Recovery check FAILED: {type(exc).__name__}.", "error")
            result = "BROKE: the app did not recover after the test."
        return result


def run_load_test(url: str, total: int, concurrency: int, ramp: bool,
                  cancel: threading.Event, log) -> str:
    url = validate_target(url)
    total = max(1, min(int(total), MAX_REQUESTS))
    concurrency = max(1, min(int(concurrency), MAX_CONCURRENCY, total))
    log(f"Starting benchmark on {url}... ({total} requests, concurrency {concurrency})", "info")
    return asyncio.run(_run(url, total, concurrency, ramp, cancel, log))
