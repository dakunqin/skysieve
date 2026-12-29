"""Return fares from SerpApi Google Flights, never a sum of two one-ways."""
from datetime import date, timedelta
from itertools import product
import logging
import httpx
from pydantic import field_validator
from .places import resolve


class _HideSearchURL(logging.Filter):
    def filter(self, record):
        return "serpapi.com/search" not in record.getMessage()


logging.getLogger("httpx").addFilter(_HideSearchURL())
from pydantic import BaseModel, Field, model_validator


class Rule(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    origin: str = Field(pattern=r"^[A-Z]{3}(,[A-Z]{3}){0,4}$")
    destination: str = Field(pattern=r"^[A-Z]{3}(,[A-Z]{3}){0,4}$")
    start: date
    end: date
    back: date
    last: date
    currency: str = Field(pattern="^(GBP|CNY|USD|EUR|HKD)$")
    target: float = Field(gt=0, allow_inf_nan=False)
    active: bool = False
    direct: bool = False

    @field_validator("origin","destination",mode="before")
    @classmethod
    def airports(cls, value):
        if not isinstance(value,str):
            raise ValueError("地点必须为文字")
        return resolve(value)

    @model_validator(mode="after")
    def dates(self):
        if not self.start <= self.end < self.back <= self.last:
            raise ValueError("日期顺序错误")
        if (1+(self.end-self.start).days)*(1+(self.last-self.back).days)>31:
            raise ValueError("每条规则最多 31 个日期组合")
        return self


def days(a, b):
    return [str(a+timedelta(days=i)) for i in range((b-a).days+1)]


def options(data, day, origins, destinations):
    rows = []
    for obj in (data.get("best_flights") or []) + (data.get("other_flights") or []):
        flights = obj.get("flights")
        if not flights or not isinstance(obj.get("price"), (float,int)) or obj["price"] <= 0:
            continue
        first, last = flights[0]["departure_airport"], flights[-1]["arrival_airport"]
        if not first["time"].startswith(day) or first["id"] not in origins.split(",") or last["id"] not in destinations.split(","):
            continue
        if obj.get("separate_tickets") or any(x.get("self_transfer") for x in obj.get("layovers", [])):
            continue
        route = " → ".join([first["id"]] + [f["arrival_airport"]["id"] for f in flights])
        carrier = " / ".join(f.get("flight_number") or f.get("airline","") for f in flights)
        rows.append((obj, f"{route} · {first['time']} 至 {last['time']} · {carrier}"))
    return sorted(rows,key=lambda r:r[0]["price"])


async def search(rule, key):
    if not key:
        raise ValueError("请先配置 SerpApi 密钥")
    if rule.start < date.today():
        raise ValueError("出发日期已过，请更新规则")
    results = []
    missed = 0
    async with httpx.AsyncClient(timeout=45) as client:
        async def request(params):
            try:
                resp = await client.get("https://serpapi.com/search.json", params=params)
            except httpx.HTTPError:
                raise ValueError("SerpApi 网络请求失败，请检查网络后重试") from None
            if resp.status_code in (401,403,429):
                raise ValueError("SerpApi 拒绝请求，请检查密钥和额度")
            if not resp.is_success:
                raise ValueError(f"SerpApi 请求失败 HTTP {resp.status_code}")
            data = resp.json()
            if data.get("error"):
                raise ValueError("SerpApi 未能完成查询，请检查机场、日期和账户状态")
            return data

        for out, ret in product(days(rule.start,rule.end),days(rule.back,rule.last)):
            params = dict(engine="google_flights", type=1, departure_id=rule.origin,
                          arrival_id=rule.destination, outbound_date=out, return_date=ret,
                          currency=rule.currency, gl="gb", hl="en", adults=1, sort_by=2,
                          stops=1 if rule.direct else 0, api_key=key)
            data = await request(params)
            candidates = options(data,out,rule.origin,rule.destination)
            selected = next((r for r in candidates if r[0].get("departure_token")),None)
            if not selected:
                missed += 1
                continue
            obj, outbound = selected
            returns = await request(dict(params,departure_token=obj["departure_token"]))
            choices = options(returns,ret,rule.destination,rule.origin)
            if not choices:
                missed += 1
                continue
            fare, inbound = choices[0]
            url=data.get("search_metadata",{}).get("google_flights_url") or ""
            if not url.startswith("https://www.google.com/travel/") or key in url or "api_key=" in url:
                url=""
            go,back=obj["flights"],fare["flights"]
            jaw=(go[-1]["arrival_airport"]["id"]!=back[0]["departure_airport"]["id"]
                 or go[0]["departure_airport"]["id"]!=back[-1]["arrival_airport"]["id"])
            results.append(dict(price=fare["price"],outbound=outbound,inbound=inbound,
                                outbound_date=out,return_date=ret,is_open_jaw=jaw,url=url))
    if not results:
        raise ValueError("未找到可核对返程的套票")
    results.sort(key=lambda r:r["price"])
    return dict(source="serpapi",fare_type="round_trip",origin=rule.origin,
                destination=rule.destination,currency=rule.currency,
                best=results[0],results=results,missed=missed)


async def roundtrip(origin, destination, date, return_date, date_end=None,
                    return_end=None, currency="GBP", direct=False, top_k=31):
    """Exact local departure dates. Use the same encrypted settings as the dashboard."""
    from .admin import settings
    if top_k < 1:
        raise ValueError("返回数量必须大于零")
    rule=Rule(name="即时查询",target=1,origin=origin,destination=destination,
              start=date,end=date_end or date,back=return_date,last=return_end or return_date,
              currency=currency.upper(),direct=direct)
    try:
        key=settings()["SERPAPI_KEY"]
    except Exception:
        raise ValueError("无法读取后台配置，请使用保存密钥的 Windows 账户") from None
    result=await search(rule,key)
    result["results"]=result["results"][:top_k]
    return result

