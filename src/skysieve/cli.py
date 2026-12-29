import asyncio
import json
from pathlib import Path
from typing import Optional
import typer
from rich.console import Console
from rich.prompt import IntPrompt
from rich.table import Table
from .audit import run_interactive_audit
from .engine import FlightSearchEngine
from .monitor import run_watch_rules
from .provider import build_default_provider

import sys
if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

app = typer.Typer(help="SkySieve：多源多机场机票搜索、成本精算与低价监控 CLI")
console = Console()


@app.command()
def oneway(
    origin: str = typer.Option(..., "--from", "-f", help="出发地，如 LON 或 LHR,MAN"),
    dest: str = typer.Option(..., "--to", "-t", help="目的地，如 TYO 或 NRT,KIX"),
    date: str = typer.Option(..., "--date", "-d", help="出发日期 YYYY-MM-DD"),
    flex_days: int = typer.Option(0, "--flex", help="向后弹性天数"),
    interline: bool = typer.Option(True, "--interline/--no-interline", help="是否启用拆段联程"),
    hubs: Optional[str] = typer.Option(None, "--hubs", help="自定义中转机场池"),
    currency: str = typer.Option("USD", "--currency", "-c", help="货币单位"),
    top: int = typer.Option(10, "--top", help="返回结果数"),
    interactive_audit: bool = typer.Option(False, "--audit", "-a", help="搜索后交互式挑选方案进行行李费精算"),
    output: str = typer.Option("table", "--output", "-o", help="输出格式: table 或 json"),
):
    """单程多机场及拆段联程搜索"""
    custom_hubs = [h.strip().upper() for h in hubs.split(",")] if hubs else None
    engine = FlightSearchEngine(provider=build_default_provider(currency=currency))
    results = asyncio.run(
        engine.search_combinations(
            origin_input=origin,
            dest_input=dest,
            start_date=date,
            flex_days=flex_days,
            include_virtual_interline=interline,
            custom_hubs=custom_hubs,
            top_k=top,
        )
    )
    if output == "json":
        typer.echo(json.dumps([r.model_dump(mode="json") for r in results], ensure_ascii=False, indent=2))
        return

    table = Table(title=f"SkySieve 单程搜索: {origin.upper()} -> {dest.upper()}")
    table.add_column("编号", style="cyan")
    table.add_column("价格", style="bold green")
    table.add_column("数据源")
    table.add_column("路线")
    table.add_column("出发时间")
    table.add_column("耗时")
    table.add_column("提示", style="yellow")

    for idx, item in enumerate(results, 1):
        srcs = "+".join(dict.fromkeys(s.source for s in item.segments))
        dep_str = item.segments[0].depart_time.strftime("%m-%d %H:%M")
        dur_str = f"{item.total_duration_minutes // 60}h{item.total_duration_minutes % 60}m"
        table.add_row(
            str(idx),
            f"{item.currency} {item.total_price:.0f}",
            srcs,
            item.route_summary,
            dep_str,
            dur_str,
            "; ".join(item.warnings) or "-",
        )
    console.print(table)

    if interactive_audit and results:
        choice = IntPrompt.ask("输入要精算附加费的方案编号 (0退出)", default=1)
        if 1 <= choice <= len(results):
            picked = results[choice - 1]
            run_interactive_audit(picked.segments, is_self_transfer=picked.is_self_transfer)


@app.command()
def roundtrip(
    ctx: typer.Context,
    origin: str = typer.Option(..., "--from", "-f", help="去程出发地，如 LON"),
    dest: str = typer.Option(..., "--to", "-t", help="去程目的地，如 TYO"),
    date: str = typer.Option(..., "--date", "-d", help="去程基准日期 YYYY-MM-DD"),
    return_date: Optional[str] = typer.Option(None,"--return-date",help="指定返程日，使用后台 SerpApi 往返套票"),
    date_end: Optional[str] = typer.Option(None,"--date-end",help="去程截止日（含）"),
    return_end: Optional[str] = typer.Option(None,"--return-end","--return-date-end",help="返程截止日（含）"),
    direct: bool = typer.Option(False,"--direct",help="套票仅直飞"),
    min_stay: int = typer.Option(5, "--min-stay", help="最少停留天数"),
    max_stay: int = typer.Option(7, "--max-stay", help="最多停留天数"),
    flex_days: int = typer.Option(1, "--flex", help="去程向后弹性天数"),
    return_from: Optional[str] = typer.Option(None, "--return-from", help="开口程：返程出发地，如 KIX"),
    return_to: Optional[str] = typer.Option(None, "--return-to", help="开口程：返程最终目的地"),
    interline: bool = typer.Option(True, "--interline/--no-interline", help="是否启用拆段联程"),
    currency: str = typer.Option("USD", "--currency", "-c", help="货币单位"),
    top: int = typer.Option(10, "--top", help="返回结果数"),
    interactive_audit: bool = typer.Option(False, "--audit", "-a", help="搜索后交互式精算行李与地面交通成本"),
    output: str = typer.Option("table", "--output", "-o", help="输出格式: table 或 json"),
):
    """指定 --return-date 查往返套票，否则按停留天数组合单程。"""
    if return_date:
        from .serp import roundtrip as query_fare
        options=("min_stay","max_stay","flex_days","interline")
        if any(ctx.get_parameter_source(k).name=="COMMANDLINE" for k in options):
            raise typer.BadParameter("套票请用 --date-end 和 --return-end 指定范围，不使用停留天数、--flex 或拆票选项")
        if return_from or return_to or interactive_audit:
            raise typer.BadParameter("套票不支持指定开口程或分段精算")
        try:
            fare=asyncio.run(query_fare(origin,dest,date,return_date,date_end,return_end,currency,direct,top))
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from None
        if output=="json":
            typer.echo(json.dumps(fare,ensure_ascii=False,indent=2))
            return
        typer.echo(f"SerpApi 往返套票 {fare['origin']} ↔ {fare['destination']} · 未匹配 {fare['missed']} 组日期")
        for row in fare["results"]:
            typer.echo(f"{fare['currency']} {row['price']}  {row['outbound']}  /  {row['inbound']}")
            if row['is_open_jaw']:
                typer.echo("返程机场不同，请核对地面交通")
            if row["url"]:
                typer.echo(row["url"])
        return
    if date_end or return_end or direct:
        raise typer.BadParameter("请同时指定 --return-date")
    engine = FlightSearchEngine(provider=build_default_provider(currency=currency))
    results = asyncio.run(
        engine.search_round_trip(
            origin_input=origin,
            dest_input=dest,
            start_date=date,
            min_stay_days=min_stay,
            max_stay_days=max_stay,
            flex_days=flex_days,
            return_from_input=return_from,
            return_to_input=return_to,
            include_virtual_interline=interline,
            top_k=top,
        )
    )
    if output == "json":
        typer.echo(json.dumps([r.model_dump(mode="json") for r in results], ensure_ascii=False, indent=2))
        return

    table = Table(title=f"SkySieve 往返/开口程: {origin.upper()} <-> {dest.upper()}")
    table.add_column("编号", style="cyan")
    table.add_column("总价", style="bold green")
    table.add_column("去程日期")
    table.add_column("停留")
    table.add_column("完整路线")
    table.add_column("提示", style="yellow")

    for idx, item in enumerate(results, 1):
        dep_str = item.outbound.segments[0].depart_time.strftime("%m-%d")
        table.add_row(
            str(idx),
            f"{item.currency} {item.total_price:.0f}",
            dep_str,
            f"{item.stay_days}天",
            item.summary,
            "; ".join(item.warnings) or "-",
        )
    console.print(table)

    if interactive_audit and results:
        choice = IntPrompt.ask("输入要精算附加费的方案编号 (0退出)", default=1)
        if 1 <= choice <= len(results):
            picked = results[choice - 1]
            all_segs = picked.outbound.segments + picked.inbound.segments
            has_self_transfer = picked.outbound.is_self_transfer or picked.inbound.is_self_transfer or picked.is_open_jaw
            run_interactive_audit(all_segs, is_self_transfer=has_self_transfer)


@app.command()
def watch(
    dashboard: bool = typer.Option(False,"--dashboard",help="执行后台启用的套票监控规则"),
    rules_file: Path = typer.Option(Path("watch_rules.json"), "--rules", "-r", help="监控规则 JSON 文件路径"),
    output: str = typer.Option("table", "--output", "-o", help="输出格式: table 或 json"),
):
    """执行价格监控规则，低于目标价自动推送告警"""
    if dashboard:
        from .admin import watch as inspect_rules
        reports=asyncio.run(inspect_rules())
        if output=="json":
            typer.echo(json.dumps(reports,ensure_ascii=False))
        else:
            typer.echo("\n".join(f"{r['rule']} · {r['status']}" for r in reports) or "没有启用且未过期的后台规则")
        return
    if not rules_file.exists():
        typer.echo(f"找不到规则文件: {rules_file}", err=True)
        raise typer.Exit(code=1)

    reports = asyncio.run(run_watch_rules(rules_file))
    if output == "json":
        typer.echo(json.dumps(reports, ensure_ascii=False, indent=2))
        return

    table = Table(title="SkySieve 机票低价监控报告")
    table.add_column("规则名称")
    table.add_column("当前最低价", style="bold green")
    table.add_column("目标阈值")
    table.add_column("推送状态")
    table.add_column("命中路线")

    for rep in reports:
        status = f"已推送 ({','.join(rep['channels']) })" if rep["channels"] else ("达标，未推送" if rep["triggered"] else "未触发")
        table.add_row(
            rep["rule"],
            f"{rep['best_price']:.0f}",
            f"{rep['target_price']:.0f}",
            status,
            rep["route"],
        )
    console.print(table)


if __name__ == "__main__":
    app()
