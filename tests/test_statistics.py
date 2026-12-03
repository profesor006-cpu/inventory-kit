"""Pruebas unitarias de la Tarea T12: Valor del inventario, ABC y recomendaciones."""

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
        self.assertAlmostEqual(df.iloc[0]["total_value"], 1500.0)

    def test_inventory_value_missing_cost_raises_insufficient_data(self):
        inv_empty = Inventory()
        inv_empty.add_one("X01", "Sin costo")
        inv_empty.receive_one("X01", 10)
        stats = InventoryStatistics(InventoryData.from_inventory(inv_empty))
        with self.assertRaises(InsufficientDataError):
            stats.inventory_value()
        inv_empty.close()

    def test_abc_analysis_ranking_and_categories(self):
        # TOR-01 ventas = 80 * 25 = 2000 (aprox 80% del total de 2500 -> Categoría A)
        # CLA-01 ventas = 50 * 10 = 500 (Categoría B)
        df = self.stats.abc_analysis("2026-01-01", "2026-12-31")
        self.assertEqual(len(df), 2)
        top = df.iloc[0]
        self.assertEqual(top["product_id"], "TOR-01")
        self.assertEqual(top["abc_category"], "A")
        self.assertAlmostEqual(top["revenue"], 2000.0)

    def test_minimum_stock_suggests_integers(self):
        df = self.stats.minimum_stock("2026-01-01", "2026-01-10", safety_days=2)
        self.assertFalse(df.empty)
        self.assertIn("suggested_minimum_stock", df.columns)
        self.assertTrue((df["suggested_minimum_stock"] >= 0).all())

    def test_restock_recommendations_never_negative(self):
        df = self.stats.restock_recommendations(
            "2026-01-01", "2026-01-10", coverage_days=30, safety_days=5
        )
        self.assertFalse(df.empty)
        self.assertIn("restock_units", df.columns)
        self.assertTrue((df["restock_units"] >= 0).all())


if __name__ == "__main__":
    unittest.main()