import asyncio
import os
import random
import logging
import re
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
from .models import FlightSegment
from .resilience import PlaywrightFallbackScraper, ProxyPool, retry_with_backoff


class BaseFlightProvider(ABC):
    @abstractmethod
    async def fetch_one_way(self, origin: str, destination: str, date_str: str) -> List[FlightSegment]:
        raise NotImplementedError


class GoogleFlightsProvider(BaseFlightProvider):
    def __init__(self, currency: str = "USD", enable_browser_fallback: bool = True):
        self.currency = currency
        self.proxy_pool = ProxyPool()
        self.enable_browser_fallback = enable_browser_fallback
        self.fallback_scraper = PlaywrightFallbackScraper(currency=currency, proxy_pool=self.proxy_pool)

    def _sync_fetch(self, origin, destination, date_str):
        from fast_flights import get_flights
        from .google import query, normalize
        q = query(origin, destination, date_str, self.currency)
        return normalize(get_flights(q, proxy=self.proxy_pool.next_proxy()), q, self.currency, "google_flights")

    async def fetch_one_way(self, origin: str, destination: str, date_str: str) -> List[FlightSegment]:
        await asyncio.sleep(random.uniform(0.25, 0.9))
        try:
            return await retry_with_backoff(
                lambda: asyncio.to_thread(self._sync_fetch, origin, destination, date_str),
                retries=3,
                base_delay=1.5,
            )
        except Exception as exc:
            logging.warning("Google Flights %s-%s: %s", origin, destination, type(exc).__name__)
            if self.enable_browser_fallback and os.getenv("DISABLE_BROWSER_FALLBACK") != "1":
                try:
                    return await self.fallback_scraper.fetch_one_way(origin, destination, date_str)
                except Exception as exc:
                    logging.warning("Playwright: %s", type(exc).__name__)
                    return []
            return []


class AmadeusFlightProvider(BaseFlightProvider):
    def __init__(self, client_id: str, client_secret: str, currency: str = "USD"):
        from amadeus import Client

        self.client = Client(hostname=os.getenv("AMADEUS_HOSTNAME", "production"), client_id=client_id, client_secret=client_secret)
        self.currency = currency

    def _sync_fetch(self, origin: str, destination: str, date_str: str) -> List[FlightSegment]:
        resp = self.client.shopping.flight_offers_search.get(
            originLocationCode=origin,
            destinationLocationCode=destination,
            departureDate=date_str,
            adults=1,
            currencyCode=self.currency,
            max=10,
        )
        segments: List[FlightSegment] = []
        for offer in resp.data or []:
            price = float(offer["price"]["total"])
            itineraries = offer.get("itineraries", [])
            if not itineraries:
                continue
            segs = itineraries[0].get("segments", [])
            if not segs:
                continue
            first_seg, last_seg = segs[0], segs[-1]
            carrier = first_seg["carrierCode"]
            flight_num = f"{carrier}{first_seg['number']}"
            bags = []
            for tp in offer.get("travelerPricings", []):
                for fd in tp.get("fareDetailsBySegment", []):
                    bags.append(fd.get("includedCheckedBags", {}).get("quantity", 0))

            duration = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", itineraries[0].get("duration", ""))
            minutes = None
            if duration:
                hours, mins = duration.groups("0")
                minutes = int(hours)*60 + int(mins)
            segments.append(
                FlightSegment(
                    source="amadeus",
                    airline=carrier,
                    flight_no=flight_num,
                    origin=origin,
                    destination=destination,
                    depart_time=datetime.fromisoformat(first_seg["departure"]["at"]),
                    arrive_time=datetime.fromisoformat(last_seg["arrival"]["at"]),
                    price=price,
                    currency=self.currency,
                    duration_minutes=minutes,
                    stops=len(segs)-1,
                    baggage_included=len(bags) == len(segs) and all(bags),
                    booking_url=f"https://www.google.com/travel/flights?q={origin}%20to%20{destination}%20{date_str}",
                )
            )
        return segments

    async def fetch_one_way(self, origin: str, destination: str, date_str: str) -> List[FlightSegment]:
        try:
            return await retry_with_backoff(
                lambda: asyncio.to_thread(self._sync_fetch, origin, destination, date_str),
                retries=2,
                base_delay=1.0,
            )
        except Exception as exc:
            logging.warning('Amadeus: %s', type(exc).__name__)
            return []


class MultiSourceProvider(BaseFlightProvider):
    def __init__(self, providers: List[BaseFlightProvider]):
        self.providers = providers
        self.cache_id = ",".join(type(p).__name__ + getattr(p, 'currency', '') for p in providers)

    async def fetch_one_way(self, origin: str, destination: str, date_str: str) -> List[FlightSegment]:
        batches = await asyncio.gather(
            *(p.fetch_one_way(origin, destination, date_str) for p in self.providers),
            return_exceptions=True,
        )
        merged: Dict[tuple, FlightSegment] = {}
        for batch in batches:
            if isinstance(batch, Exception):
                continue
            for seg in batch:
                dedup_key = (seg.depart_time.strftime("%Y-%m-%d %H:%M"), seg.airline, seg.arrive_time, seg.currency)
                if dedup_key not in merged or seg.price < merged[dedup_key].price:
                    merged[dedup_key] = seg
        return sorted(merged.values(), key=lambda x: x.price)


def build_default_provider(currency: str = "USD") -> BaseFlightProvider:
    currency = currency.upper()
    providers: List[BaseFlightProvider] = []
    if os.getenv("DISABLE_GOOGLE_FLIGHTS") != "1":
        providers.append(GoogleFlightsProvider(currency=currency))

    cid = os.getenv("AMADEUS_CLIENT_ID")
    csec = os.getenv("AMADEUS_CLIENT_SECRET")
    if cid and csec:
        providers.append(AmadeusFlightProvider(client_id=cid, client_secret=csec, currency=currency))

    if not providers:
        raise ValueError("没有启用任何机票数据源")
    return MultiSourceProvider(providers)
