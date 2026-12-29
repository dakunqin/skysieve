from typing import Optional
from mcp.server.fastmcp import FastMCP
from .audit import estimate_segment_addons
from .engine import FlightSearchEngine
from .models import FlightSegment
from .provider import build_default_provider

mcp = FastMCP("skysieve")


@mcp.tool()
async def search_oneway_flights(
    origin: str,
    destination: str,
    date: str,
    flex_days: int = 1,
    include_virtual_interline: bool = True,
    custom_hubs: Optional[str] = None,
    currency: str = "USD",
    top_k: int = 10,
) -> list[dict]:
    """搜索多机场及拆段联程单程机票组合。"""
    engine = FlightSearchEngine(provider=build_default_provider(currency=currency))
    hub_list = [h.strip().upper() for h in custom_hubs.split(",")] if custom_hubs else None
    results = await engine.search_combinations(
        origin_input=origin,
        dest_input=destination,
        start_date=date,
        flex_days=flex_days,
        include_virtual_interline=include_virtual_interline,
        custom_hubs=hub_list,
        top_k=top_k,
    )
    return [r.model_dump(mode="json") for r in results]


@mcp.tool()
async def search_roundtrip_or_openjaw_flights(
    origin: str,
    destination: str,
    date: str,
    min_stay_days: int = 5,
    max_stay_days: int = 7,
    flex_days: int = 1,
    return_from: Optional[str] = None,
    return_to: Optional[str] = None,
    include_virtual_interline: bool = True,
    currency: str = "USD",
    top_k: int = 10,
) -> list[dict]:
    """搜索多机场往返及开口程(Open-Jaw)机票组合。"""
    engine = FlightSearchEngine(provider=build_default_provider(currency=currency))
    results = await engine.search_round_trip(
        origin_input=origin,
        dest_input=destination,
        start_date=date,
        min_stay_days=min_stay_days,
        max_stay_days=max_stay_days,
        flex_days=flex_days,
        return_from_input=return_from,
        return_to_input=return_to,
        include_virtual_interline=include_virtual_interline,
        top_k=top_k,
    )
    return [r.model_dump(mode="json") for r in results]


@mcp.tool()
async def search_roundtrip_fares(
    origin: str, destination: str, date: str, return_date: str,
    date_end: Optional[str] = None, return_end: Optional[str] = None,
    currency: str = "GBP", direct: bool = False, top_k: int = 31,
) -> dict:
    """使用后台 SerpApi 查询往返套票总价。地点可填国家（代表机场）、机场名或三字码。
    日期 YYYY-MM-DD，截止日含当天，省略为单日。每组最多两次请求，最多31组。
    """
    from .serp import roundtrip
    return await roundtrip(origin,destination,date,return_date,date_end,return_end,currency,direct,top_k)


@mcp.tool()
def estimate_true_flight_cost(
    segments: list[dict],
    checked_bags: int = 1,
    need_seat: bool = False,
    ground_transfer_cost: float = 0.0,
) -> dict:
    """精算航段加上托运行李、选座及地面交通后的真实落地总价。"""
    parsed = [FlightSegment(**s) for s in segments]
    if not parsed or len({s.currency for s in parsed}) != 1:
        raise ValueError("请提供同币种的航段")
    if checked_bags < 0 or ground_transfer_cost < 0:
        raise ValueError("费用和行李件数不能为负")
    rows = [estimate_segment_addons(s, checked_bags, need_seat) for s in parsed]
    base_sum = sum(r["base_price"] for r in rows)
    addon_sum = sum(r["bag_cost"] + r["seat_cost"] for r in rows)
    return {
        "currency": parsed[0].currency,
        "base_total": base_sum,
        "addons_total": addon_sum,
        "ground_transfer_cost": ground_transfer_cost,
        "grand_total": round(base_sum + addon_sum + ground_transfer_cost, 2),
        "breakdown": rows,
    }


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
