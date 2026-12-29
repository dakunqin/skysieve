import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
import uuid
from contextlib import closing
from datetime import datetime, date
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from contextlib import asynccontextmanager, suppress
import logging
import time

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import win32crypt
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route
from pydantic import ValidationError

from .monitor import send_notifications
from .serp import Rule, search
from .places import preview

HOME = Path.home()/".skysieve"
TASK = "SkySieve-ReturnWatch"
HOST = "127.0.0.1:" + str(int(os.getenv("SKYSIEVE_PORT", "8790")))
KEYS = "SERPAPI_KEY TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID FEISHU_WEBHOOK_URL SMTP_HOST SMTP_PORT SMTP_USER SMTP_PASS ALERT_EMAIL_TO".split()


def sql(stmt, args=()):
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(HOME/"admin.db",timeout=10)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY,v)")
        db.execute("CREATE TABLE IF NOT EXISTS history(id TEXT, time TEXT, data TEXT)")
        return db.execute(stmt,args).fetchall()


def get(key, default=None):
    rows=sql("SELECT v FROM kv WHERE k=?",(key,))
    return rows[0][0] if rows else default


def put(key,value):
    sql("INSERT OR REPLACE INTO kv VALUES(?,?)",(key,value))


def cipher(create=False):
    from cryptography.fernet import Fernet
    path = HOME/"settings.key"
    if create and not path.exists():
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(Fernet.generate_key())
        except FileExistsError:
            pass
    return Fernet(path.read_bytes())


def settings():
    blob=get("secret")
    saved = {}
    if blob:
        raw = win32crypt.CryptUnprotectData(blob,None,None,None,0)[1] if WINDOWS else cipher().decrypt(blob)
        saved = json.loads(raw)
    return {k:saved.get(k,os.getenv(k,"")) for k in KEYS}


def configure(changes):
    config=settings()
    if any(changes.get(k,config[k])!=config[k] for k in ("SMTP_HOST","SMTP_PORT")) and config["SMTP_PASS"] and "SMTP_PASS" not in changes:
        raise ValueError("修改 SMTP 主机时需重新输入授权码")
    for k,v in changes.items():
        if k in KEYS:
            config[k]=v.strip()
    url=config["FEISHU_WEBHOOK_URL"]
    if url and not url.startswith("https://open.feishu.cn/open-apis/bot/v2/hook/"):
        raise ValueError("请使用飞书自定义机器人 HTTPS Webhook")
    if config["SMTP_PORT"] and not 1<=int(config["SMTP_PORT"])<=65535:
        raise ValueError("SMTP 端口无效")
    raw = json.dumps(config).encode()
    encrypted = win32crypt.CryptProtectData(raw,"SkySieve",None,None,None,0) if WINDOWS else cipher(create=True).encrypt(raw)
    put("secret",encrypted)


def rules():
    return {k[2:]:json.loads(v) for k,v in sql("SELECT k,v FROM kv WHERE k LIKE 'r:%'")}


def schedule(hours=None):
    def call(*args):
        return subprocess.run(["schtasks.exe",*args],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,timeout=15)
    if hours is not None:
        if hours not in (0,1,3,6,12,24):
            raise ValueError("频率无效")
        if not WINDOWS:
            put("next_run", time.time()+hours*3600)
            put("hours",hours)
            return hours
        if hours:
            cmd=f'"{sys.executable}" -m skysieve.admin watch'
            res=call("/Create","/TN",TASK,"/SC","HOURLY","/MO",str(hours),"/TR",cmd,"/IT","/F")
        else:
            res=call("/Delete","/TN",TASK,"/F")
        if res.returncode:
            raise ValueError("任务计划操作失败，请检查当前 Windows 用户权限")
        put("hours",hours)
    if not WINDOWS:
        return get("hours",0)
    return get("hours",0) if call("/Query","/TN",TASK).returncode==0 else 0


async def notify(cfg,title,body):
    reports=[]
    for label,fields in [("Telegram",KEYS[1:3]),("飞书",KEYS[3:4]),("邮件",KEYS[4:])]:
        part={k:cfg[k] for k in fields if cfg[k]}
        if not part:
            continue
        try:
            sent=await asyncio.to_thread(lambda: asyncio.run(send_notifications(title,body,part)))
        except Exception:
            sent=[]
        reports.append(label+("成功" if sent else "失败"))
    return "、".join(reports) or "未配置推送"


async def run(uid,alert=False):
    rule=Rule(**rules()[uid])
    now=datetime.now().isoformat(timespec="seconds")
    data={"currency":rule.currency,"status":"已记录"}
    try:
        cfg=settings()
        result=await search(rule,cfg["SERPAPI_KEY"])
        data.update(result)
        fare=result["best"]
        price=fare["price"]
        if urlparse(fare["url"]).hostname!="www.google.com":
            fare["url"]=""
        if alert and price<=rule.target and price<=get("sent:"+uid,float("inf"))-5:
            msg=f"路线：{fare['outbound']} / {fare['inbound']}，行李及联程保障请复核。{fare['url']}"
            data["status"]=await notify(cfg,f"{rule.name} {rule.currency} {price}",msg)
            if "成功" in data["status"]:
                put("sent:"+uid,price)
    except ValueError as exc:
        data["status"]=str(exc)[:120] if type(exc)==ValueError else "响应格式异常"
    except Exception:
        data["status"]="查询失败，请检查网络、凭据或服务状态"
    sql("INSERT INTO history VALUES(?,?,?)",(uid,now,json.dumps(data)))
    return data["status"]


async def watch():
    reports=[]
    for uid,r in rules().items():
        if r["active"] and r["start"]>=str(date.today()):
            reports.append(dict(rule=r["name"],status=await run(uid,True)))
    return reports


async def api(req):
    if req.headers.get("host")!=HOST or req.headers.get("origin")!="http://"+HOST or req.headers.get("content-type")!="application/json":
        return JSONResponse({},403)
    try:
        body=await req.json()
        op=body["op"]
        uid=body.get("id","")
        if uid and not re.fullmatch("[a-f0-9]{32}",uid):
            raise ValueError("invalid rule")
        msg="已保存"
        if op=="preview":
            return JSONResponse({k:preview(body[k]) for k in ("origin","destination")})
        if op=="save":
            r=Rule(**body["rule"])
            old=rules().get(uid)
            if old and any(old[k]!=v for k,v in r.model_dump(mode="json").items() if k not in ("active","name","target")):
                uid=""
                sql("DELETE FROM kv WHERE k=?",("r:"+body["id"],))
            uid=uid or uuid.uuid4().hex
            put("r:"+uid,r.model_dump_json())
        elif op=="delete":
            sql("DELETE FROM kv WHERE k=?",("r:"+uid,))
            msg="已移除"
        elif op=="config":
            configure(body["values"])
        elif op=="schedule":
            await asyncio.to_thread(schedule,body["hours"])
        elif op=="run":
            msg=await run(uid)
        elif op=="test":
            msg=await notify(settings(),"SkySieve 测试","路线：测试消息，推送已连接。")
        elif op=="state":
            history={}
            for k in rules():
                history[k]=[dict(time=t,**json.loads(d)) for t,d in sql("SELECT time,data FROM history WHERE id=? ORDER BY rowid DESC LIMIT 200",(k,))]
            return JSONResponse(dict(rules=rules(),history=history,hours=await asyncio.to_thread(schedule),
                                     configured=[k for k,v in settings().items() if v]))
        return JSONResponse(dict(msg=msg,id=uid))
    except ValidationError as exc:
        err=exc.errors()[0]
        return JSONResponse(dict(msg=err["msg"].removeprefix("Value error, ") if err["type"]=="value_error" else "请检查地点、日期与目标价"),400)
    except ValueError as e:
        return JSONResponse(dict(msg=str(e)[:100]),400)
    except KeyError:
        return JSONResponse(dict(msg="参数无效或操作失败，请检查配置和任务计划权限"),400)
    except Exception:
        return JSONResponse(dict(msg="本机操作失败，请检查运行账户及数据目录权限"),500)


async def tick():
    hours = schedule()
    if hours and time.time() >= get("next_run",0):
        put("next_run", time.time()+hours*3600)
        await watch()


async def worker():
    while True:
        try:
            await tick()
        except Exception:
            logging.error("SkySieve scheduled check failed")
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app):
    task = None if WINDOWS else asyncio.create_task(worker())
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


async def index(req):
    return HTMLResponse(Path(__file__).with_name("admin.html").read_text(encoding="utf8"),
                        headers={"Content-Security-Policy":"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})


app=Starlette(lifespan=lifespan,routes=[Route("/",index),Route("/api",api,methods=["POST"])])


def main():
    if sys.argv[1:]==["watch"]:
        asyncio.run(watch())
    else:
        uvicorn.run(app,host=os.getenv("SKYSIEVE_BIND","127.0.0.1"),port=8790,access_log=False)


if __name__=="__main__":
    main()
