from typing import Dict, List
from rich.console import Console
from rich.prompt import Confirm, FloatPrompt, IntPrompt
from rich.table import Table
from .models import FlightSegment

console = Console()

LCC_FEE_ESTIMATES: Dict[str, Dict[str, float]] = {
    "RYANAIR": {"bag": 45.0, "seat": 15.0},
    "EASYJET": {"bag": 42.0, "seat": 14.0},
    "WIZZ": {"bag": 48.0, "seat": 16.0},
    "SCOOT": {"bag": 55.0, "seat": 18.0},
    "AIRASIA": {"bag": 40.0, "seat": 12.0},
    "SPRING": {"bag": 45.0, "seat": 15.0},
    "ZIPAIR": {"bag": 65.0, "seat": 20.0},
}
DEFAULT_FEE_ESTIMATE = {"bag": 50.0, "seat": 15.0}


def estimate_segment_addons(seg: FlightSegment, checked_bags: int, need_seat: bool) -> dict:
    key = seg.airline.upper()
    rates = next((v for k, v in LCC_FEE_ESTIMATES.items() if k in key), DEFAULT_FEE_ESTIMATE)

    billable_bags = max(0, checked_bags - (1 if seg.baggage_included else 0))
    bag_cost = billable_bags * rates["bag"]
    seat_cost = rates["seat"] if need_seat else 0.0
    return {
        "segment": f"{seg.origin}->{seg.destination} ({seg.airline})",
        "base_price": seg.price,
        "bag_cost": bag_cost,
        "seat_cost": seat_cost,
        "true_total": round(seg.price + bag_cost + seat_cost, 2),
        "included_note": "含1件托运" if seg.baggage_included else "裸票价(按航段补购)",
    }


def run_interactive_audit(
    segments: List[FlightSegment],
    is_self_transfer: bool = False,
    checked_bags: int | None = None,
    need_seat: bool | None = None,
    ground_transfer_cost: float | None = None,
) -> dict:
    if checked_bags is None:
        checked_bags = IntPrompt.ask("请输入每人托运行李件数", default=1)
    if need_seat is None:
        need_seat = Confirm.ask("是否需要提前付费选座（如同行连坐/选腿部空间）?", default=False)
    if ground_transfer_cost is None:
        default_ground = 35.0 if is_self_transfer else 0.0
        ground_transfer_cost = FloatPrompt.ask(
            "预估中转重办值机/同城换机场/开口程地面交通成本", default=default_ground
        )

    rows = [estimate_segment_addons(s, checked_bags, need_seat) for s in segments]
    base_sum = sum(r["base_price"] for r in rows)
    addon_sum = sum(r["bag_cost"] + r["seat_cost"] for r in rows)
    grand_total = round(base_sum + addon_sum + ground_transfer_cost, 2)

    table = Table(title="下单前真实落地成本精算单")
    table.add_column("航段")
    table.add_column("票面裸价")
    table.add_column("行李政策")
    table.add_column("预估行李费", style="yellow")
    table.add_column("预估选座费", style="yellow")
    table.add_column("单段实付", style="bold green")

    for r in rows:
        table.add_row(
            r["segment"],
            f"{r['base_price']:.0f}",
            r["included_note"],
            f"+{r['bag_cost']:.0f}",
            f"+{r['seat_cost']:.0f}",
            f"{r['true_total']:.0f}",
        )
    console.print(table)
    console.print(
        f"[bold]汇总对比[/bold]: 票面总价 [cyan]{base_sum:.0f}[/cyan] + 附加费 [yellow]{addon_sum:.0f}[/yellow] "
        f"+ 地面/中转杂费 [yellow]{ground_transfer_cost:.0f}[/yellow] = [bold green]真实预估总价 {grand_total:.0f}[/bold green]"
    )
    if is_self_transfer:
        console.print("[bold red]⚠️ 风险提示[/bold red]: 非联程自转按航段分别收取行李费，且前序延误不保后序航班。")

    return {
        "base_total": base_sum,
        "addons_total": addon_sum,
        "ground_transfer_cost": ground_transfer_cost,
        "grand_total": grand_total,
        "breakdown": rows,
    }
