from typing import Dict, List

AIRPORT_POOLS: Dict[str, List[str]] = {
    "LON": ["LHR", "LGW", "STN", "LTN", "LCY"],
    "TYO": ["HND", "NRT"],
    "OSA": ["KIX", "ITM"],
    "NYC": ["JFK", "EWR", "LGA"],
    "SHA": ["PVG", "SHA", "HGH"],
    "BJS": ["PEK", "PKX"],
    "PAR": ["CDG", "ORY"],
    "SEL": ["ICN", "GMP"],
    "MIL": ["MXP", "LIN", "BGY"],
}

DEFAULT_HUBS: List[str] = ["HKG", "ICN", "SIN", "IST", "DXB", "DOH"]


def expand_airports(code_or_list: str) -> List[str]:
    result: List[str] = []
    for item in code_or_list.upper().split(","):
        item = item.strip()
        if not item:
            continue
        if item in AIRPORT_POOLS:
            result.extend(AIRPORT_POOLS[item])
        else:
            result.append(item)
    return list(dict.fromkeys(result))
