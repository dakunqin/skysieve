"""Offline name resolution. Airport data: OurAirports, scheduled service snapshot."""
import json
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from babel import Locale

HUBS = {
    "GB":"LHR,LGW,MAN,EDI,BHX", "CN":"PEK,PVG,CAN,PKX,SZX",
    "US":"JFK,LAX,SFO,ORD,ATL", "JP":"HND,NRT,KIX,NGO,FUK",
    "FR":"CDG,ORY,NCE,LYS,MRS", "DE":"FRA,MUC,BER,DUS,HAM",
    "AU":"SYD,MEL,BNE,PER,ADL", "CA":"YYZ,YVR,YUL,YYC,YEG",
    "KR":"ICN,GMP,PUS,CJU,TAE", "IT":"FCO,MXP,VCE,BGY,BLQ",
    "TH":"BKK,DMK,HKT,CNX,KBV", "SG":"SIN", "HK":"HKG",
}
ALIASES = {
    "LHR":"伦敦希思罗 希思罗 Heathrow", "LGW":"伦敦盖特威克 盖特威克 Gatwick",
    "MAN":"曼彻斯特 曼城", "EDI":"爱丁堡", "BHX":"伯明翰", "STN":"斯坦斯特德",
    "LCY":"伦敦城市", "LTN":"卢顿", "PVG":"浦东 上海浦东", "SHA":"虹桥 上海虹桥",
    "PEK":"北京首都 首都", "PKX":"北京大兴 大兴", "CAN":"广州白云 白云",
    "SZX":"深圳宝安 宝安", "HKG":"香港国际 赤鱲角", "TFU":"成都天府 天府",
    "CTU":"成都双流 双流", "CKG":"重庆江北", "HND":"东京羽田 羽田", "NRT":"东京成田 成田",
    "CDG":"巴黎戴高乐 戴高乐", "JFK":"纽约肯尼迪 肯尼迪", "SIN":"新加坡樟宜 樟宜",
}


def norm(text):
    s=unicodedata.normalize("NFKD",text.casefold())
    s="".join(c for c in s if c.isalnum())
    return re.sub(r"(?:国际机场|国际机場|机场|機場|internationalairport|airport)$", "", s)


@lru_cache(maxsize=1)
def catalog():
    data=json.loads(Path(__file__).with_name("airports.json").read_text(encoding="utf8"))
    names=defaultdict(set)
    pools=defaultdict(list)
    countries={"uk":"GB","usa":"US","prc":"CN","中国大陆":"CN","中华人民共和国":"CN","greatbritain":"GB"}
    for code,(country,size,*labels) in sorted(data.items(),key=lambda pair:pair[1][1]):
        pools[country].append(code)
        for label in labels+ALIASES.get(code,"").split():
            names[norm(label)].add(code)
    for lang in ("zh","en"):
        labels=Locale.parse(lang).territories
        for country in pools:
            countries[country.lower()]=country
            if country in labels:
                countries[norm(labels[country])]=country
    return data,names,pools,countries


def resolve(value):
    data,names,pools,countries=catalog()
    result=[]
    for raw in re.split("[,，、;；]",value):
        raw=raw.strip()
        token=norm(raw)
        if not token:
            raise ValueError("请输入国家名、机场名或机场三字码")
        if raw.upper()=="LON":
            codes=["LHR","LGW","STN","LTN","LCY"]
        elif raw.upper() in data:
            codes=[raw.upper()]
        elif token in countries:
            cc=countries[token]
            codes=HUBS[cc].split(",") if cc in HUBS else pools[cc][:5]
        else:
            codes=sorted(names.get(token,()))
            if not codes:
                raise ValueError(f"找不到「{raw}」，请填写机场全名或三字码")
            if len(codes)>1:
                raise ValueError(f"「{raw}」对应多个机场，请选择三字码："+",".join(codes))
        result.extend(codes)
    result=list(dict.fromkeys(result))
    if len(result)>5:
        raise ValueError("每边最多 5 个机场，请缩小范围")
    return ",".join(result)


def preview(value):
    data=catalog()[0]
    return " · ".join(f"{k} {data[k][2]}" for k in resolve(value).split(","))
