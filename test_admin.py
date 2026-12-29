import unittest
from unittest.mock import AsyncMock, patch
from tempfile import TemporaryDirectory
from pathlib import Path
from skysieve.serp import Rule, search
from skysieve import admin


def offer(a,b,day,price,token=None):
    return {"price":price,"departure_token":token,"flights":[{
        "departure_airport":{"id":a,"time":day+" 07:00"},
        "arrival_airport":{"id":b,"time":day+" 21:00"}}]}


class AdminTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=patch.object(admin,'HOME',Path(tmp.name))
        home.start()
        self.addCleanup(home.stop)
        self.r=Rule(name="Demo",origin="LHR,LGW",destination="PVG",start="2030-01-08",
                    end="2030-01-10",back="2030-02-08",last="2030-02-10",currency="GBP",target=500)

    async def test_exact_dates(self):
        seen=[]
        async def response(url,params):
            import httpx
            a,b=params["outbound_date"],params["return_date"]
            if "departure_token" in params:
                self.assertEqual(params["departure_token"],a+b)
                seen.append((a,b))
                flights=[offer("PVG","LHR",b,475),offer("PVG","LHR","2030-02-11",20)]
            else:
                flights=[offer("LHR","PVG",a,460,a+b)]
            return httpx.Response(200,json={"other_flights":flights})
        with patch("httpx.AsyncClient.get",new=AsyncMock(side_effect=response)):
            result=await search(self.r,"dummy")
        self.assertEqual(len(set(seen)),9)
        self.assertEqual(result["best"]["price"],475)

    async def test_no_unconfirmed_fares(self):
        import httpx
        with patch("httpx.AsyncClient.get",return_value=httpx.Response(200,json={})):
            with self.assertRaises(ValueError):
                await search(self.r,"dummy")

    async def test_history_and_notification(self):
        admin.put("r:demo",self.r.model_dump_json())
        result={"best":dict(price=490,outbound="a",inbound="b",url="")}
        with patch.object(admin,"search",return_value=result), patch.object(admin,"notify",return_value="邮件成功") as n:
            await admin.run("demo")
            n.assert_not_called()
            await admin.run("demo",True)
            await admin.run("demo",True)
            n.assert_awaited_once()
        self.assertEqual(admin.sql("SELECT count(*) FROM history")[0][0],3)

    def test_invalid_range(self):
        with self.assertRaises(ValueError):
            Rule(**{**self.r.model_dump(),"last":"2030-02-01"})


class SharedEntryTests(unittest.TestCase):
    def test_places(self):
        from skysieve.places import resolve
        self.assertEqual(resolve("英国"),resolve("United Kingdom"))
        self.assertEqual(resolve("China"),"PEK,PVG,CAN,PKX,SZX")
        self.assertEqual(resolve("伦敦希思罗机场，London Heathrow Airport,Gatwick"),"LHR,LGW")
        self.assertEqual(resolve("上海浦东国际机场"),"PVG")
        with self.assertRaises(ValueError):
            resolve("未知国际机场")
        with self.assertRaises(ValueError):
            resolve("英国,中国")

    def test_shared_key(self):
        import asyncio,json,httpx
        from typer.testing import CliRunner
        from skysieve.cli import app
        from skysieve.mcp_server import mcp
        seen=[]
        async def response(url,params):
            seen.append(params)
            row=(offer("PVG","LGW","2030-02-09",500) if "departure_token" in params else
                 offer("LHR","PVG","2030-01-09",450,"choice"))
            return httpx.Response(200,json={"best_flights":[row]})
        with TemporaryDirectory() as tmp, patch.object(admin,"HOME",Path(tmp)),patch("httpx.AsyncClient.get",new=AsyncMock(side_effect=response)):
            admin.configure({"SERPAPI_KEY":"fake-test-key"})
            cli=CliRunner().invoke(app,["roundtrip","-f","英国","-t","浦东机场","-d","2030-01-09","--return-date","2030-02-09","-c","GBP","-o","json"])
            self.assertEqual(cli.exit_code,0,str(cli.exception)+cli.output)
            result=json.loads(cli.output)
            self.assertTrue(result["best"]["is_open_jaw"])
            self.assertEqual(result["best"]["price"],500)
            args=dict(origin="英国",destination="上海浦东",date="2030-01-09",return_date="2030-02-09")
            tool=asyncio.run(mcp.call_tool("search_roundtrip_fares",args))
            self.assertIn("500",str(tool))
            self.assertNotIn("fake-test-key",cli.output+str(tool))
            self.assertEqual(len(seen),4)
            self.assertTrue(all(p["api_key"]=="fake-test-key" for p in seen))
            self.assertEqual(seen[:2],seen[2:])

class ContainerTests(unittest.IsolatedAsyncioTestCase):
    async def test_settings_and_due_checks(self):
        with TemporaryDirectory() as tmp, patch.object(admin,"HOME",Path(tmp)), patch.object(admin,"WINDOWS",False), patch.object(admin,"watch",new_callable=AsyncMock) as watch:
            admin.configure({"SERPAPI_KEY":"temporary-sample"})
            self.assertNotIn(b"temporary-sample",admin.get("secret"))
            self.assertEqual(admin.settings()["SERPAPI_KEY"],"temporary-sample")
            admin.schedule(3)
            await admin.tick()
            watch.assert_not_awaited()
            admin.put("next_run",1)
            await admin.tick()
            await admin.tick()
            watch.assert_awaited_once()
            admin.schedule(0)
            await admin.tick()
            watch.assert_awaited_once()
