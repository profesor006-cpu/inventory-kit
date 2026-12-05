import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from inventorykit import (Inventory, InventoryData, InventoryStatistics, InventoryEvent,
                          EventType, Filter, Projection, Sort, InvalidProjectionError,
                          InvalidSortError, InvalidFilterError, ProductNotFoundError,
                          InsufficientDataError)


class TestConsultas(unittest.TestCase):
    def setUp(self):
        self.inv = Inventory()
        self.addCleanup(self.inv.close)
        self.inv.add_one("A", "Martillo", attributes={"color": None, "brand": "X"})
        self.inv.add_one("B", "Clavos", attributes={"color": "rojo"})
        self.inv.add_one("C", "Taladro")
        self.inv.receive_one("A", 5)
        self.inv.receive_one("B", 10)

    def test_projection_validates_all_values(self):
        self.assertEqual(Projection({}).to_dict(), {})
        for fields in ({"id": "bad", "name": 1}, {"id": True, "name": 1}, {"id": []}, {"id": 0, "name": 1}):
            with self.subTest(fields=fields), self.assertRaises(InvalidProjectionError):
                Projection(fields)
        with self.assertRaises(InvalidSortError):
            Sort({"id": True})

    def test_query_pipeline(self):
        result = self.inv.find(Filter({"stock": {"$gte": 5}}), Projection({"id": 1, "stock": 1}), Sort({"stock": -1}), limit=1, skip=1)
        self.assertEqual(result, [{"id": "A", "stock": 5}])
        self.assertEqual(len(self.inv.find(projection=Projection({}))), 3)
        self.assertEqual(self.inv.find(limit=0), [])
        with self.assertRaises(ValueError):
            self.inv.find(skip=-1)
        self.assertEqual(self.inv.find_one(Filter({"id": "B"}))["stock"], 10)
        self.assertIsNone(self.inv.find_one(Filter({"id": "missing"})))

    def test_query_errors(self):
        with self.assertRaises(InvalidFilterError):
            self.inv.find(Filter({"invalid": 1}))
        with self.assertRaises(InvalidProjectionError):
            self.inv.find(projection=Projection({"invalid": 1}))
        with self.assertRaises(InvalidSortError):
            self.inv.find(sort=Sort({"invalid": 1}))

    def test_inactive_and_event_counts(self):
        self.inv.delete_one("C")
        self.assertEqual(self.inv.count_products(), 2)
        self.assertEqual(self.inv.count_products(include_inactive=True), 3)
        self.assertEqual(len(self.inv.find(include_inactive=True)), 3)
        f = Filter({"product_id": "C"})
        self.assertEqual(self.inv.count_events(f), 2)
        self.assertEqual(len(self.inv.find_events(f)), 2)
        self.assertEqual(self.inv.find_event(f)["type"], EventType.PRODUCT_CREATED)

    def test_json_null_missing_and_literal(self):
        data = InventoryData.from_inventory(self.inv)
        external = InventoryData.from_dataframe(data.get_products(), {}, "products")
        cases = [({"attributes.color": None}, ["A"]),
                 ({"attributes.color": {"$exists": False}}, ["C"]),
                 ({"attributes.color": {"$ne": None}}, ["B"])]
        for conditions, expected in cases:
            f = Filter(conditions)
            self.assertEqual([row["id"] for row in self.inv.find(f)], expected)
            self.assertEqual(external.get_products(f)["id"].tolist(), expected)

    def test_update_contract(self):
        self.assertEqual(self.inv.update_one(Filter({"id": "A"}), {"name": "Nuevo", "$set": {"unit_cost": 20}, "$unset": {"brand": True}}), 1)
        product = self.inv.get_one("A")
        self.assertEqual(product.name, "Nuevo")
        self.assertEqual(product.attributes, {"color": None, "unit_cost": 20})
        self.assertEqual(self.inv.update_many(Filter({"stock": {"$gt": 0}}), {"category": "Fijaciones"}), 2)
        for f in (None, Filter({}), Filter({"$or": [{}, {"id": "A"}]})):
            for method in (self.inv.update_one, self.inv.update_many):
                with self.assertRaises(InvalidFilterError):
                    method(f, {"name": "No modificar"})

    def test_update_rollback(self):
        self.inv._storage.conn.execute("CREATE TRIGGER fail_update BEFORE UPDATE ON products WHEN OLD.id = 'B' BEGIN SELECT RAISE(ABORT, 'test'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.inv.update_many(Filter({"stock": {"$gt": 0}}), {"name": "No modificar"})
        self.assertEqual(self.inv.get_one("A").name, "Martillo")

    def test_data_projection_including_empty(self):
        data = InventoryData.from_inventory(self.inv)
        p = Projection({"id": 1, "name": 1})
        self.assertEqual(data.get_products(projection=p).columns.tolist(), ["id", "name"])
        self.assertEqual(data.get_products(Filter({"id": "missing"}), p).columns.tolist(), ["id", "name"])
        self.assertEqual(data.get_events(projection=Projection({"quantity": 1})).columns.tolist(), ["quantity"])
        result = data.get_products(Filter({"id": "missing"}), Projection({"attributes": 0}))
        self.assertIn("stock", result.columns)
        self.assertNotIn("attributes", result.columns)


class TestStock(unittest.TestCase):
    def test_adjust_minimum_history_and_models(self):
        with Inventory() as inv:
            p = inv.add_one("A", "Producto", attributes={"nested": {"n": 1}})
            p.to_dict()["attributes"]["nested"]["n"] = 2
            self.assertEqual(p.attributes["nested"]["n"], 1)
            inv.receive_one("A", 10)
            self.assertEqual(inv.adjust_stock("A", 13).type, EventType.STOCK_ADJUSTED_IN)
            self.assertEqual(inv.adjust_stock("A", 4).type, EventType.STOCK_ADJUSTED_OUT)
            self.assertIsNone(inv.adjust_stock("A", 4))
            inv.set_minimum_stock("A", 4)
            self.assertEqual(inv.low_stock(), [])
            inv.set_minimum_stock("A", 5)
            self.assertEqual(inv.low_stock(), [{"id": "A", "name": "Producto", "stock": 4, "minimum_stock": 5}])
            self.assertEqual(inv.stock_at("A", "2000-01-01"), 0)
            self.assertEqual(inv.stock_at("A", "2100-01-01"), 4)
            self.assertEqual(InventoryData.from_inventory(inv).get_stock_at("2100-01-01")["stock"].tolist(), [4])
            with self.assertRaises(ProductNotFoundError):
                inv.stock_at("missing", "2100-01-01")
            e = inv.history("A")[-1]
            d = e.to_dict()
            self.assertEqual(InventoryEvent(**d), e)
            d["attributes"]["test"] = 1
            self.assertNotEqual(InventoryEvent(**d), e)
            inv.adjust_stock("A", 0)
            inv.delete_one("A")
            self.assertEqual(inv.stock_at("A", "2100-01-01"), 0)

    def test_legacy_check_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.db"
            with Inventory(path) as inv:
                inv.add_one("A", "Producto")
                inv.receive_one("A", 8)
            conn = sqlite3.connect(path)
            conn.executescript("""ALTER TABLE events RENAME TO old_events;
            CREATE TABLE events (id INTEGER PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id),
            type TEXT NOT NULL CHECK(type IN ('PRODUCT_CREATED','PRODUCT_DELETED','STOCK_RECEIVED','STOCK_REMOVED')),
            quantity INTEGER NOT NULL, timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO events SELECT id, product_id, type, quantity, timestamp FROM old_events;
            DROP TABLE old_events;""")
            conn.close()
            with Inventory(path) as inv:
                self.assertEqual(inv.stock("A"), 8)
                inv.adjust_stock("A", 6)
                self.assertEqual(inv.stock("A"), 6)
                self.assertEqual(len(inv.history("A")), 3)


class TestEstadisticas(unittest.TestCase):
    def setUp(self):
        products = pd.DataFrame({"id": ["A", "B"], "name": ["A", "B"], "stock": [6, 5], "unit_cost": [10, 20]})
        events = pd.DataFrame({"id": [1, 2, 3], "product_id": ["A", "B", "A"],
                               "timestamp": ["2026-01-01", "2026-01-01", "2026-01-02"],
                               "type": ["STOCK_RECEIVED", "STOCK_RECEIVED", "STOCK_REMOVED"],
                               "quantity": [10, 5, 4], "reason": ["purchase", "purchase", "sale"],
                               "unit_price": [None, None, 20]})
        self.products = InventoryData.from_dataframe(products, {}, "products")
        self.events = InventoryData.from_dataframe(events, {}, "events")
        self.data = InventoryData.from_sources(self.products, self.events, complete_history=True)
        self.stats = InventoryStatistics(self.data)
        self.start, self.end = "2026-01-01", "2026-01-03"

    def test_sales_and_movements(self):
        s = self.stats
        self.assertEqual(s.top_products(self.start, self.end)["units_sold"].tolist(), [4])
        self.assertEqual(s.least_sold_products(self.start, self.end)["product_id"].tolist(), ["B", "A"])
        self.assertEqual(s.sales_by_period(self.start, self.end)["units_sold"].tolist(), [0, 4, 0])
        self.assertEqual(s.peak_periods(self.start, self.end)["units_sold"].tolist(), [4])
        self.assertEqual(s.movement_summary(self.start, self.end)["stock_effect"].sum(), 11)

    def test_history_turnover_and_dead_stock(self):
        s = self.stats
        history = self.data.get_stock_at("2026-01-02")
        self.assertEqual(history["stock"].tolist(), [6, 5])
        evolution = s.stock_evolution(self.start, self.end)
        self.assertEqual(evolution[evolution.product_id == "A"]["stock"].iloc[-1], 6)
        turnover = s.stock_turnover(self.start, self.end).set_index("product_id")
        self.assertAlmostEqual(turnover.loc["A", "turnover"], 4 / ((10 + 6 + 6) / 3))
        self.assertEqual(s.dead_stock(5, as_of="2026-01-04")["product_id"].tolist(), ["B"])
        partial = InventoryData.from_sources(self.products, self.events)
        with self.assertRaises(InsufficientDataError):
            partial.get_stock_at("2026-01-02")

    def test_unknown_prices_do_not_become_zero(self):
        with Inventory() as inv:
            inv.add_one("A", "Producto")
            inv.receive_one("A", 10)
            inv.remove_one("A", 2, attributes={"reason": "sale", "unit_price": 5})
            inv.remove_one("A", 1, attributes={"reason": "sale"})
            with self.assertRaises(InsufficientDataError):
                InventoryStatistics(InventoryData.from_inventory(inv)).abc_analysis("2000-01-01", "2100-01-01")


if __name__ == "__main__":
    unittest.main()
