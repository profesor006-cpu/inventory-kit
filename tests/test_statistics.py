"""Pruebas unitarias de la Tarea T12: Valor del inventario, ABC, reposición y compatibilidad."""

import os
import sqlite3
import tempfile
import unittest

import pandas as pd

from inventorykit import InsufficientDataError, Inventory
from inventorykit.data import InventoryData
from inventorykit.statistics import InventoryStatistics


class TestStatisticsEconomic(unittest.TestCase):
    """Verifica los cálculos económicos y de reposición de InventoryStatistics."""

    def setUp(self):
        self.inv = Inventory()
        # Creamos productos con costos unitarios y plazos de entrega del proveedor
        self.inv.add_one(
            "TOR-01",
            "Tornillos",
            category="Fijación",
            attributes={"unit_cost": 10.0, "lead_time_days": 5},
        )
        self.inv.add_one(
            "CLA-01",
            "Clavos",
            category="Fijación",
            attributes={"unit_cost": 5.0, "lead_time_days": 3},
        )
        self.inv.add_one(
            "MAR-01",
            "Martillos",
            category="Herramientas",
            attributes={"unit_cost": 150.0, "lead_time_days": 10},
        )

        # Ingresamos stock inicial
        self.inv.receive_one("TOR-01", 100)
        self.inv.receive_one("CLA-01", 200)
        self.inv.receive_one("MAR-01", 10)

        # Registramos ventas con precios históricos y motivo "sale"
        self.inv.remove_one(
            "TOR-01", 80, attributes={"reason": "sale", "unit_price": 25.0}
        )
        self.inv.remove_one(
            "CLA-01", 50, attributes={"reason": "sale", "unit_price": 10.0}
        )

        self.data = InventoryData.from_inventory(self.inv)
        self.stats = InventoryStatistics(self.data)

    def tearDown(self):
        self.inv.close()

    def test_inventory_value_success(self):
        # TOR-01: saldo 20 * 10 = 200
        # CLA-01: saldo 150 * 5 = 750
        # MAR-01: saldo 10 * 150 = 1500 (mayor valor)
        df = self.stats.inventory_value()
        self.assertEqual(len(df), 3)
        self.assertEqual(df.iloc[0]["product_id"], "MAR-01")
        self.assertAlmostEqual(df.iloc[0]["inventory_value"], 1500.0)

    def test_inventory_value_partial_missing_cost_keeps_nan(self):
        self.inv.add_one("SIN-01", "Sin costo", category="Otros")
        self.inv.receive_one("SIN-01", 5)

        df = self.stats.inventory_value()
        sin_row = df[df["product_id"] == "SIN-01"].iloc[0]
        self.assertTrue(pd.isna(sin_row["inventory_value"]))
        # Los productos sin costo quedan ordenados al final
        self.assertEqual(df.iloc[-1]["product_id"], "SIN-01")

    def test_inventory_value_missing_cost_raises_insufficient_data(self):
        inv_empty = Inventory()
        inv_empty.add_one("X01", "Sin costo")
        inv_empty.receive_one("X01", 10)
        stats = InventoryStatistics(InventoryData.from_inventory(inv_empty))
        with self.assertRaises(InsufficientDataError):
            stats.inventory_value()
        inv_empty.close()

    def test_abc_analysis_ranking_and_categories(self):
        # TOR-01 ventas = 80 * 25 = 2000 (80% del total de 2500 -> Clase A)
        # CLA-01 ventas = 50 * 10 = 500 (20% restante -> Clase B)
        df = self.stats.abc_analysis("2026-01-01", "2026-12-31")
        self.assertEqual(len(df), 2)
        top = df.iloc[0]
        self.assertEqual(top["product_id"], "TOR-01")
        self.assertEqual(top["abc_class"], "A")
        self.assertAlmostEqual(top["revenue"], 2000.0)
        self.assertAlmostEqual(top["cumulative_percentage"], 80.0)
        self.assertEqual(df.iloc[1]["abc_class"], "B")
        self.assertAlmostEqual(df.iloc[1]["cumulative_percentage"], 100.0)

    def test_minimum_stock_suggests_integers_and_preserves_missing_lead_time(self):
        self.inv.add_one("SIN-LT", "Sin plazo", category="Otros")
        df = self.stats.minimum_stock("2026-01-01", "2026-12-31", safety_days=2)
        self.assertFalse(df.empty)
        self.assertIn("reorder_point", df.columns)
        known = df[df["product_id"] != "SIN-LT"]["reorder_point"]
        self.assertTrue((known >= 0).all())
        missing = df[df["product_id"] == "SIN-LT"]["reorder_point"].iloc[0]
        self.assertTrue(pd.isna(missing))

    def test_restock_recommendations_never_negative(self):
        df = self.stats.restock_recommendations(
            "2026-01-01", "2026-12-31", coverage_days=30, safety_days=5
        )
        self.assertFalse(df.empty)
        self.assertIn("restock_quantity", df.columns)
        self.assertTrue((df["restock_quantity"] >= 0).all())


class TestEventAttributesAndMigration(unittest.TestCase):
    """Verifica persistencia de atributos de eventos y migración de esquemas SQLite previos."""

    def test_event_attributes_returned_by_receive_remove_and_history(self):
        with Inventory(":memory:") as inv:
            inv.add_one("P01", "Producto 1")
            ev_in = inv.receive_one("P01", 10, attributes={"supplier": "ACME"})
            ev_out = inv.remove_one(
                "P01", 3, attributes={"reason": "sale", "unit_price": 12.5}
            )
            self.assertEqual(ev_in.attributes, {"supplier": "ACME"})
            self.assertEqual(
                ev_out.attributes, {"reason": "sale", "unit_price": 12.5}
            )
            hist = inv.history("P01")
            self.assertEqual(hist[-2].attributes, {"supplier": "ACME"})
            self.assertEqual(
                hist[-1].attributes, {"reason": "sale", "unit_price": 12.5}
            )

    def test_legacy_sqlite_schema_migrates_events_attributes(self):
        fd, path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(fd)
        try:
            # Creamos una base con el esquema antiguo de main (sin columna attributes en events)
            conn = sqlite3.connect(path)
            conn.execute(
                """CREATE TABLE products (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                    category TEXT,
                    description TEXT,
                    attributes TEXT NOT NULL DEFAULT '{}'
                )"""
            )
            conn.execute(
                """CREATE TABLE events (
                    id INTEGER PRIMARY KEY,
                    product_id TEXT NOT NULL REFERENCES products(id),
                    type TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            conn.execute(
                "INSERT INTO products (id, name, attributes) VALUES ('LEG-1', 'Legado', '{\"unit_cost\": 50}')"
            )
            conn.execute(
                "INSERT INTO events (product_id, type, quantity) VALUES ('LEG-1', 'STOCK_RECEIVED', 10)"
            )
            conn.commit()
            conn.close()

            with Inventory(path) as inv:
                events = inv.find_events()
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]["attributes"], {})

                sale = inv.remove_one(
                    "LEG-1", 2, attributes={"reason": "sale", "unit_price": 100.0}
                )
                self.assertEqual(
                    sale.attributes, {"reason": "sale", "unit_price": 100.0}
                )
                self.assertEqual(inv.stock("LEG-1"), 8)
        finally:
            if os.path.exists(path):
                os.remove(path)


if __name__ == "__main__":
    unittest.main()
