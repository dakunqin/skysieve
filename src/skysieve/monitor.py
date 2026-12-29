from contextlib import closing
import json
import os
import smtplib
import ssl
import sqlite3
from email.message import EmailMessage
from pathlib import Path
from typing import List, Optional
import httpx
from pydantic import BaseModel
from .engine import FlightSearchEngine
from .provider import build_default_provider


class WatchRule(BaseModel):
    name: str
    trip_type: str = "roundtrip"
    origin: str
    destination: str
    date: str
    flex_days: int = 1
    min_stay_days: int = 5
    max_stay_days: int = 7
    return_from: Optional[str] = None
    return_to: Optional[str] = None
    target_price: float
    currency: str = "USD"
    include_virtual_interline: bool = True


class AlertStateStore:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or Path.home() / ".cache" / "skysieve" / "alerts.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alert_history (
                    rule_name TEXT PRIMARY KEY,
                    best_notified_price REAL NOT NULL
                )
                """
            )

    def should_notify(self, rule_name: str, current_price: float) -> bool:
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            row = conn.execute(
                "SELECT best_notified_price FROM alert_history WHERE rule_name = ?",
                (rule_name,),
            ).fetchone()
            return row is None or current_price <= row[0] - 5

    def record(self, rule_name, current_price):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                    "INSERT OR REPLACE INTO alert_history (rule_name, best_notified_price) VALUES (?, ?)",
                    (rule_name, current_price),
                )



async def send_notifications(title: str, body: str, settings=None) -> List[str]:
    env = os.environ if settings is None else settings
    sent_channels: List[str] = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        tg_token = env.get("TELEGRAM_BOT_TOKEN")
        tg_chat_id = env.get("TELEGRAM_CHAT_ID")
        if tg_token and tg_chat_id:
            resp = await client.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat_id, "text": f"✈️ {title}\n\n{body}", "disable_web_page_preview": True},
            )
            if resp.is_success:
                sent_channels.append("telegram")

        feishu_webhook = env.get("FEISHU_WEBHOOK_URL")
        if feishu_webhook:
            resp = await client.post(
                feishu_webhook,
                json={"msg_type": "text", "content": {"text": f"✈️ {title}\n\n{body}"}},
            )
            if resp.is_success and resp.json().get("code") == 0:
                sent_channels.append("feishu")

    smtp_host = env.get("SMTP_HOST")
    smtp_user = env.get("SMTP_USER")
    smtp_pass = env.get("SMTP_PASS")
    mail_to = env.get("ALERT_EMAIL_TO")
    if smtp_host and smtp_user and smtp_pass and mail_to:
        msg = EmailMessage()
        msg["Subject"] = f"[SkySieve低价提醒] {title}"
        msg["From"] = smtp_user
        msg["To"] = mail_to
        msg.set_content(body)
        smtp_port = int(env.get("SMTP_PORT", "465"))
        with smtplib.SMTP_SSL(smtp_host, smtp_port, context=ssl.create_default_context(), timeout=15) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        sent_channels.append("email")

    return sent_channels


async def run_watch_rules(rules_file: Path) -> List[dict]:
    raw_rules = json.loads(rules_file.read_text(encoding="utf-8"))
    rules = [WatchRule(**r) for r in raw_rules]
    store = AlertStateStore()
    reports: List[dict] = []

    for rule in rules:
        engine = FlightSearchEngine(provider=build_default_provider(currency=rule.currency), max_concurrency=4)
        if rule.trip_type == "oneway":
            opts = await engine.search_combinations(
                origin_input=rule.origin,
                dest_input=rule.destination,
                start_date=rule.date,
                flex_days=rule.flex_days,
                include_virtual_interline=rule.include_virtual_interline,
                top_k=3,
            )
            if not opts:
                continue
            best = opts[0]
            route_desc = best.route_summary
            dep_desc = best.segments[0].depart_time.strftime("%Y-%m-%d %H:%M")
            link = best.segments[0].booking_url
            warn_desc = "; ".join(best.warnings) or "无"
        else:
            opts = await engine.search_round_trip(
                origin_input=rule.origin,
                dest_input=rule.destination,
                start_date=rule.date,
                min_stay_days=rule.min_stay_days,
                max_stay_days=rule.max_stay_days,
                flex_days=rule.flex_days,
                return_from_input=rule.return_from,
                return_to_input=rule.return_to,
                include_virtual_interline=rule.include_virtual_interline,
                top_k=3,
            )
            if not opts:
                continue
            best = opts[0]
            route_desc = best.summary
            dep_desc = f"去程 {best.outbound.segments[0].depart_time.strftime('%Y-%m-%d')} (停留{best.stay_days}天)"
            link = best.outbound.segments[0].booking_url
            warn_desc = "; ".join(best.warnings) or "无"

        triggered = False
        channels: List[str] = []
        if best.total_price <= rule.target_price and store.should_notify(rule.name, best.total_price):
            triggered = True
            title = f"{rule.name}: {rule.currency} {best.total_price:.0f} (目标 ≤ {rule.target_price:.0f})"
            body = f"路线: {route_desc}\n时间: {dep_desc}\n风险提示: {warn_desc}\n比价链接: {link}"
            channels = await send_notifications(title, body)
            if channels:
                store.record(rule.name, best.total_price)

        reports.append(
            {
                "rule": rule.name,
                "best_price": best.total_price,
                "target_price": rule.target_price,
                "triggered": triggered,
                "channels": channels,
                "route": route_desc,
            }
        )
    return reports



