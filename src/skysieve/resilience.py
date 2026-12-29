import asyncio
import os
import random
import re
from datetime import datetime, timedelta
from typing import Awaitable, Callable, List, Optional, TypeVar
from .models import FlightSegment

T = TypeVar("T")


class ProxyPool:
    def __init__(self, proxies: Optional[List[str]] = None):
        raw = os.getenv("SKYSIEVE_PROXIES", "")
        env_list = [p.strip() for p in raw.split(",") if p.strip()]
        self.proxies = proxies if proxies is not None else env_list
        self._index = 0

    def next_proxy(self) -> Optional[str]:
        if not self.proxies:
            return None
        proxy = self.proxies[self._index % len(self.proxies)]
        self._index += 1
        return proxy


async def retry_with_backoff(
    fn: Callable[[], Awaitable[T]],
    retries: int = 3,
    base_delay: float = 1.5,
    max_delay: float = 15.0,
) -> T:
    last_exc: Optional[Exception] = None
    for attempt in range(retries):
        try:
            return await fn()
        except Exception as exc:
            last_exc = exc
            if attempt == retries - 1:
                break
            jitter = random.uniform(0.2, 1.0)
            delay = min(max_delay, base_delay * (2**attempt) + jitter)
            await asyncio.sleep(delay)
    raise last_exc  # type: ignore[misc]


class PlaywrightFallbackScraper:
    def __init__(self, currency: str = "USD", proxy_pool: Optional[ProxyPool] = None):
        self.currency = currency
        self.proxy_pool = proxy_pool or ProxyPool()

    async def fetch_one_way(self, origin: str, destination: str, date_str: str) -> List[FlightSegment]:
        from playwright.async_api import async_playwright

        from .google import query, normalize, link
        from fast_flights.parser import parse
        q = query(origin, destination, date_str, self.currency)
        url = link(q)
        proxy_url = self.proxy_pool.next_proxy()
        launch_kwargs: dict = {"headless": True}
        if proxy_url:
            launch_kwargs["proxy"] = {"server": proxy_url}

        segments: List[FlightSegment] = []
        async with async_playwright() as p:
            from pathlib import Path
            if not Path(p.chromium.executable_path).exists() and os.name == "nt":
                launch_kwargs["channel"] = "msedge"
            browser = await p.chromium.launch(**launch_kwargs)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                ),
                locale="en-US",
            )
            page = await context.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=25000)
                if page.url.startswith("https://consent.google.com/"):
                    await page.get_by_role("button", name="Reject all", exact=True).first.click(timeout=8000)
                    await page.wait_for_url("https://www.google.com/travel/**", timeout=20000)
                await page.wait_for_selector('script[class~="ds:1"]', state="attached", timeout=12000)
                segments = normalize(parse(await page.content()), q, self.currency, "playwright_fallback")
            finally:
                await browser.close()
        return segments
