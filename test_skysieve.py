import unittest
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from skysieve.engine import FlightSearchEngine
from skysieve.cache import SQLiteCache
from skysieve.models import FlightSegment
from skysieve.monitor import AlertStateStore
from skysieve.mcp_server import mcp, estimate_true_flight_cost
from skysieve.airports import expand_airports


class Fixture:
    currency = "USD"
    calls = 0

    async def fetch_one_way(self, origin, destination, date):
        self.calls += 1
        dep = datetime.fromisoformat(date).replace(hour=6 if origin == "HKG" else 22)
        return [FlightSegment(airline="Test", flight_no="T1", origin=origin,
                              destination=destination, depart_time=dep,
                              arrive_time=dep+timedelta(hours=4), currency=self.currency,
                              price=50 if "HKG" in (origin, destination) else 150)]


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.provider = Fixture()
        with patch("skysieve.engine.SQLiteCache", return_value=SQLiteCache(self.db)):
            self.engine = FlightSearchEngine(self.provider)

    async def test_split(self):
        result = await self.engine.search_combinations("LHR","NRT","2027-01-01",custom_hubs=["HKG"])
        self.assertEqual([o.total_price for o in result], [100,150])
        self.assertTrue(result[0].is_self_transfer)
        self.assertEqual(result[0].total_duration_minutes,720)

    async def test_openjaw(self):
        result = await self.engine.search_round_trip("LHR","NRT","2027-01-01",
            return_from_input="KIX", min_stay_days=3,max_stay_days=3,flex_days=0,include_virtual_interline=False)
        self.assertTrue(result[0].is_open_jaw)
        self.assertEqual(result[0].inbound.segments[0].depart_time.day,5)

    async def test_cache(self):
        for currency in ["USD","USD","GBP"]:
            self.provider.currency = currency
            result = await self.engine._query_leg("LHR","NRT","2027-01-01")
            self.assertEqual(result[0].currency,currency)
        self.assertEqual(self.provider.calls,2)

    async def test_cost(self):
        legs = await self.provider.fetch_one_way("LHR","NRT","2027-01-01")
        self.assertEqual(estimate_true_flight_cost([legs[0].model_dump()],1,True,10)["grand_total"],225)

    async def test_tools(self):
        self.assertEqual({t.name for t in await mcp.list_tools()},
                         {"search_oneway_flights","search_roundtrip_or_openjaw_flights",
                          "search_roundtrip_fares","estimate_true_flight_cost"})

    def test_alert(self):
        store = AlertStateStore(self.db)
        self.assertTrue(store.should_notify("a",100))
        store.record("a",100)
        self.assertFalse(store.should_notify("a",96))
        self.assertTrue(store.should_notify("a",95))

    def test_pool(self):
        self.assertEqual(expand_airports("tyo, NRT"),["HND","NRT"])
