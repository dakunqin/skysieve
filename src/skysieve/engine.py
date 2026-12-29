import asyncio
from datetime import datetime, timedelta
from typing import List, Optional, Set, Tuple
from .airports import DEFAULT_HUBS, expand_airports
from .cache import SQLiteCache
from .models import FlightSegment, ItineraryOption, RoundTripOption
from .provider import BaseFlightProvider


class FlightSearchEngine:
    def __init__(
        self,
        provider: BaseFlightProvider,
        max_concurrency: int = 6,
        min_layover_mins: int = 180,
        max_layover_mins: int = 1440,
    ):
        self.provider = provider
        self.semaphore = asyncio.Semaphore(max_concurrency)
        self.cache = SQLiteCache()
        self.min_layover = min_layover_mins
        self.max_layover = max_layover_mins

    async def _query_leg(self, origin: str, dest: str, date_str: str) -> List[FlightSegment]:
        if origin == dest:
            return []
        cache_key = f"v3:{getattr(self.provider, 'cache_id', getattr(self.provider, 'currency', 'default'))}:{origin}:{dest}:{date_str}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return [FlightSegment(**item) for item in cached]

        async with self.semaphore:
            segments = await self.provider.fetch_one_way(origin, dest, date_str)
            if segments:
                self.cache.set(cache_key, [s.model_dump() for s in segments])
            return segments

    def _date_range(self, start_date: str, flex_days: int) -> List[str]:
        base = datetime.fromisoformat(start_date).date()
        return [(base + timedelta(days=i)).isoformat() for i in range(flex_days + 1)]

    def _collect_leg_tasks(
        self, origins: List[str], dests: List[str], dates: List[str], include_interline: bool, hubs: List[str]
    ) -> Set[Tuple[str, str, str]]:
        tasks: Set[Tuple[str, str, str]] = set()
        for d in dates:
            for o in origins:
                for dst in dests:
                    tasks.add((o, dst, d))
                    if include_interline:
                        next_d = (datetime.fromisoformat(d).date() + timedelta(days=1)).isoformat()
                        for h in hubs:
                            if h not in origins and h not in dests:
                                tasks.add((o, h, d))
                                tasks.add((h, dst, d))
                                tasks.add((h, dst, next_d))
        return tasks

    def _build_itineraries(
        self,
        origins: List[str],
        dests: List[str],
        dates: List[str],
        leg_map: dict,
        include_interline: bool,
        hubs: List[str],
    ) -> List[ItineraryOption]:
        options: List[ItineraryOption] = []
        for d in dates:
            for o in origins:
                for dst in dests:
                    for seg in leg_map.get((o, dst, d), []):
                        dur = seg.duration_minutes or int((seg.arrive_time - seg.depart_time).total_seconds() // 60)
                        warnings = [] if seg.baggage_included else ["可能不含免费托运行李"]
                        options.append(
                            ItineraryOption(
                                segments=[seg],
                                total_price=seg.price,
                                currency=seg.currency,
                                total_duration_minutes=dur,
                                is_self_transfer=False,
                                warnings=warnings,
                            )
                        )
                    if include_interline:
                        next_d = (datetime.fromisoformat(d).date() + timedelta(days=1)).isoformat()
                        for h in hubs:
                            for s1 in leg_map.get((o, h, d), []):
                                for s2 in leg_map.get((h, dst, d), []) + leg_map.get((h, dst, next_d), []):
                                    layover = int((s2.depart_time - s1.arrive_time).total_seconds() // 60)
                                    if s1.currency == s2.currency and self.min_layover <= layover <= self.max_layover:
                                        total_dur = int((s2.arrive_time - s1.depart_time).total_seconds() // 60)
                                        if s1.duration_minutes and s2.duration_minutes:
                                            total_dur = s1.duration_minutes + layover + s2.duration_minutes
                                        options.append(
                                            ItineraryOption(
                                                segments=[s1, s2],
                                                total_price=round(s1.price + s2.price, 2),
                                                currency=s1.currency,
                                                total_duration_minutes=total_dur,
                                                is_self_transfer=True,
                                                warnings=["非联程自转：需重办托运并注意签证"],
                                            )
                                        )
        return options

    async def search_combinations(
        self,
        origin_input: str,
        dest_input: str,
        start_date: str,
        flex_days: int = 0,
        include_virtual_interline: bool = True,
        custom_hubs: Optional[List[str]] = None,
        top_k: int = 15,
    ) -> List[ItineraryOption]:
        origins = expand_airports(origin_input)
        dests = expand_airports(dest_input)
        dates = self._date_range(start_date, flex_days)
        if top_k < 1 or flex_days < 0:
            raise ValueError("结果数必须为正，弹性天数不能为负")
        hubs = custom_hubs if custom_hubs else DEFAULT_HUBS

        tasks = list(self._collect_leg_tasks(origins, dests, dates, include_virtual_interline, hubs))
        results = await asyncio.gather(*(self._query_leg(o, dst, d) for o, dst, d in tasks))
        leg_map = dict(zip(tasks, results))

        options = self._build_itineraries(origins, dests, dates, leg_map, include_virtual_interline, hubs)
        options.sort(key=lambda x: (x.total_price, x.total_duration_minutes))
        return options[:top_k]

    async def search_round_trip(
        self,
        origin_input: str,
        dest_input: str,
        start_date: str,
        min_stay_days: int = 5,
        max_stay_days: int = 7,
        flex_days: int = 1,
        return_from_input: Optional[str] = None,
        return_to_input: Optional[str] = None,
        include_virtual_interline: bool = True,
        custom_hubs: Optional[List[str]] = None,
        top_k: int = 15,
    ) -> List[RoundTripOption]:
        out_origins = expand_airports(origin_input)
        out_dests = expand_airports(dest_input)
        in_origins = expand_airports(return_from_input) if return_from_input else out_dests
        in_dests = expand_airports(return_to_input) if return_to_input else out_origins
        if top_k < 1 or flex_days < 0:
            raise ValueError("结果数必须为正，弹性天数不能为负")
        hubs = custom_hubs if custom_hubs else DEFAULT_HUBS

        out_dates = self._date_range(start_date, flex_days)
        async def collect(origins, destinations, dates):
            tasks = sorted(self._collect_leg_tasks(origins, destinations, dates, include_virtual_interline, hubs))
            results = await asyncio.gather(*(self._query_leg(*task) for task in tasks))
            return self._build_itineraries(origins, destinations, dates, dict(zip(tasks, results)), include_virtual_interline, hubs)

        if not 0 <= min_stay_days <= max_stay_days:
            raise ValueError("停留天数范围无效")
        out_options = await collect(out_origins, out_dests, out_dates)
        in_dates = sorted({
            (ob.segments[-1].arrive_time.date() + timedelta(days=stay)).isoformat()
            for ob in out_options for stay in range(min_stay_days, max_stay_days + 1)
        })
        in_options = await collect(in_origins, in_dests, in_dates)

        out_options.sort(key=lambda x: x.total_price)
        in_options.sort(key=lambda x: x.total_price)

        pairs: List[RoundTripOption] = []
        for ob in out_options:
            if len(pairs) >= top_k:
                pairs = sorted(pairs, key=lambda x: x.total_price)[:top_k]
                if ob.total_price + in_options[0].total_price >= pairs[-1].total_price:
                    break
            ob_arr_date = ob.segments[-1].arrive_time.date()
            for ib in in_options:
                if ob.currency != ib.currency or ib.segments[0].depart_time <= ob.segments[-1].arrive_time:
                    continue
                ib_dep_date = ib.segments[0].depart_time.date()
                stay = (ib_dep_date - ob_arr_date).days
                if min_stay_days <= stay <= max_stay_days:
                    is_open_jaw = (
                        ob.segments[-1].destination != ib.segments[0].origin
                        or ob.segments[0].origin != ib.segments[-1].destination
                    )
                    warnings = list(dict.fromkeys(ob.warnings + ib.warnings))
                    if is_open_jaw:
                        warnings.insert(0, "开口程：需自行安排目的地城市间地面交通")
                    pairs.append(
                        RoundTripOption(
                            outbound=ob,
                            inbound=ib,
                            total_price=round(ob.total_price + ib.total_price, 2),
                            currency=ob.currency,
                            stay_days=stay,
                            is_open_jaw=is_open_jaw,
                            warnings=warnings,
                        )
                    )

        pairs.sort(key=lambda x: x.total_price)
        return pairs[:top_k]
