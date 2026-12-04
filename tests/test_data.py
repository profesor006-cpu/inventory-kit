import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from inventorykit import (
    EventType,
    Filter,
    InsufficientDataError,
    InvalidProjectionError,
    Inventory,
    InventoryData,
    InventoryStatistics,
    Projection,
)


class TestDataCleaningAndNormalization(unittest.TestCase):
    def test_from_csv_products_cleans_and_preserves_leading_zeros(self):
        csv_content = (
            "sku,nombre,categoria,existencias,costo,plazo,activo\n"
            " 001 , Martillo , Herramientas , 10 , $ 150.50 , 5 , si \n"
            " 001 , Martillo Duplicado , Herramientas , 99 , 999 , 1 , si \n"
            "   , Producto Sin ID , Otros , 5 , 10 , 2 , si \n"
            " 002 , Clavos ,  , 25 ,  ,  , false \n"
        )
        mapping = {
            "sku": "id",
            "nombre": "name",
            "categoria": "category",
            "existencias": "stock",
            "costo": "unit_cost",
            "plazo": "lead_time_days",
            "activo": "active",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "products.csv"
            path.write_text(csv_content, encoding="utf-8")

            data = InventoryData.from_csv(str(path), mapping, "products")
            df = data.get_products()

            self.assertEqual(len(df), 2)
            self.assertEqual(df["id"].tolist(), ["001", "002"])
            self.assertEqual(df["name"].tolist(), ["Martillo", "Clavos"])
            self.assertEqual(df["stock"].tolist(), [10, 25])
            self.assertAlmostEqual(df.loc[0, "unit_cost"], 150.5)
            self.assertTrue(pd.isna(df.loc[1, "unit_cost"]))
            self.assertTrue(pd.isna(df.loc[1, "lead_time_days"]))
            self.assertEqual(df["active"].tolist(), [True, False])

            # Fuente de productos devuelve DataFrame vacío para eventos
            self.assertTrue(data.get_events().empty)

    def test_refresh_csv_reloads_and_cleans(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "products.csv"
            path.write_text("id,name,stock\nP1,Tornillo,10\n", encoding="utf-8")

            data = InventoryData.from_csv(str(path), {}, "products")
            self.assertEqual(data.get_products()["stock"].tolist(), [10])

            path.write_text("id,name,stock\nP1,Tornillo,30\nP2,Tuerca,15\n", encoding="utf-8")
            data.refresh()
            self.assertEqual(data.get_products()["id"].tolist(), ["P1", "P2"])
            self.assertEqual(data.get_products()["stock"].tolist(), [30, 15])

    def test_from_api_without_and_with_records_path(self):
        mock_response = Mock()
        mock_response.json.return_value = [
            {"code": "010", "title": "Pinza", "qty": "8", "cost": "200"}
        ]
        mock_response.raise_for_status.return_value = None

        with patch("inventorykit.data.requests.get", return_value=mock_response):
            data = InventoryData.from_api(
                "https://api.example.com/products",
                {"code": "id", "title": "name", "qty": "stock", "cost": "unit_cost"},
                "products",
            )
        df = data.get_products()
        self.assertEqual(df["id"].tolist(), ["010"])
        self.assertEqual(df["stock"].tolist(), [8])

        nested_response = Mock()
        nested_response.json.return_value = {
            "data": {
                "items": [
                    {"sku": "P1", "fecha": "2026-02-01", "cant": 4, "precio": 50}
                ]
            }
        }
        nested_response.raise_for_status.return_value = None

        with patch("inventorykit.data.requests.get", return_value=nested_response):
            sales = InventoryData.from_api(
                "https://api.example.com/sales",
                {"sku": "product_id", "fecha": "timestamp", "cant": "quantity", "precio": "unit_price"},
                "sales",
                records_path="data.items",
            )
        ev = sales.get_events()
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev.loc[0, "type"], EventType.STOCK_REMOVED)
        self.assertEqual(ev.loc[0, "reason"], "sale")
        self.assertEqual(ev.loc[0, "quantity"], 4)

    def test_normalize_dates_handles_mixed_and_invalid_values(self):
        data = InventoryData()
        raw = pd.DataFrame(
            {
                "timestamp": [
                    "2026-01-10",
                    "2026-01-15T12:30:00Z",
                    "2026-01-20 14:00:00-03:00",
                    "fecha-invalida",
                    "   ",
                ]
            }
        )
        normalized = data._normalize_dates(raw)
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(normalized["timestamp"]))
        self.assertEqual(str(normalized["timestamp"].dt.tz), "UTC")
        self.assertEqual(normalized["timestamp"].notna().tolist(), [True, True, True, False, False])

    def test_normalize_event_types_aliases_and_signs(self):
        raw = pd.DataFrame(
            {
                "product_id": ["P1", "P1", "P1", "P1", "P1", "P1"],
                "type": ["entrada", "venta", "ajuste", "ajuste", "STOCK_RECEIVED", "salida"],
                "quantity": [20, -5, 3, -2, -4, -7],
                "timestamp": [
                    "2026-01-01",
                    "2026-01-02",
                    "2026-01-03",
                    "2026-01-04",
                    "2026-01-05",
                    "2026-01-06",
                ],
            }
        )
        data = InventoryData.from_dataframe(raw, {}, "events")
        events = data.get_events()

        self.assertEqual(
            events["type"].tolist(),
            [
                EventType.STOCK_RECEIVED,
                EventType.STOCK_REMOVED,
                EventType.STOCK_ADJUSTED_IN,
                EventType.STOCK_ADJUSTED_OUT,
                EventType.STOCK_REMOVED,
                EventType.STOCK_REMOVED,
            ],
        )
        self.assertEqual(events["quantity"].tolist(), [20, 5, 3, 2, 4, 7])
        self.assertEqual(events.loc[1, "reason"], "sale")
        self.assertIn("id", events.columns)

    def test_handle_missing_values_and_duplicates_with_dict_attributes(self):
        raw = pd.DataFrame(
            {
                "product_id": ["P1", "P1", None, "P2"],
                "type": ["STOCK_RECEIVED", "STOCK_RECEIVED", "STOCK_RECEIVED", "STOCK_REMOVED"],
                "quantity": [10, 10, 5, 3],
                "timestamp": ["2026-01-01", "2026-01-01", "2026-01-02", "invalid-date"],
                "attributes": [{"note": "a"}, {"note": "a"}, {"note": "b"}, {"note": "c"}],
            }
        )
        data = InventoryData.from_dataframe(raw, {}, "events")
        events = data.get_events()
        # Fila 1 duplicada de fila 0; fila 2 sin product_id; fila 3 fecha inválida -> queda solo 1 fila
        self.assertEqual(len(events), 1)
        self.assertEqual(events.loc[0, "product_id"], "P1")
        self.assertEqual(events.loc[0, "quantity"], 10)

    def test_clean_is_idempotent_and_errors_when_uninitialized(self):
        empty = InventoryData()
        with self.assertRaises(InsufficientDataError):
            empty.clean()

        raw = pd.DataFrame({"id": ["P1"], "name": ["  Sierra  "], "stock": ["12"]})
        data = InventoryData.from_dataframe(raw, {}, "products")
        first = data.get_products()
        data.clean()
        second = data.get_products()
        pd.testing.assert_frame_equal(first, second)


class TestDataValidation(unittest.TestCase):
    def test_validate_schema_raises_insufficient_data_on_missing_columns(self):
        data = InventoryData()
        with self.assertRaises(InsufficientDataError):
            data._validate_schema(pd.DataFrame({"id": ["P1"]}), "products")
        with self.assertRaises(InsufficientDataError):
            data._validate_schema(pd.DataFrame({"product_id": ["P1"]}), "events")
        with self.assertRaises(InsufficientDataError):
            data._validate_schema(pd.DataFrame({"product_id": ["P1"]}), "sales")

    def test_validate_schema_detects_invalid_values(self):
        data = InventoryData()

        bad_product = pd.DataFrame({"id": ["P1"], "name": ["Martillo"], "unit_cost": [-5.0]})
        with self.assertRaises(ValueError):
            data._validate_schema(bad_product, "products")

        bad_event_type = pd.DataFrame(
            {
                "product_id": ["P1"],
                "type": ["INVENTED_EVENT"],
                "quantity": [5],
                "timestamp": pd.to_datetime(["2026-01-01"], utc=True),
            }
        )
        with self.assertRaises(ValueError):
            data._validate_schema(bad_event_type, "events")

        bad_zero_qty = pd.DataFrame(
            {
                "product_id": ["P1"],
                "type": [EventType.STOCK_RECEIVED],
                "quantity": [0],
                "timestamp": pd.to_datetime(["2026-01-01"], utc=True),
            }
        )
        with self.assertRaises(ValueError):
            data._validate_schema(bad_zero_qty, "events")

        bad_lifecycle_qty = pd.DataFrame(
            {
                "product_id": ["P1"],
                "type": [EventType.PRODUCT_CREATED],
                "quantity": [3],
                "timestamp": pd.to_datetime(["2026-01-01"], utc=True),
            }
        )
        with self.assertRaises(ValueError):
            data._validate_schema(bad_lifecycle_qty, "events")

    def test_validate_references(self):
        data = InventoryData()
        products = pd.DataFrame({"id": ["P1", "P2"], "name": ["A", "B"]})
        valid_events = pd.DataFrame({"product_id": ["P1", "P2"]})
        data._validate_references(products, valid_events)

        broken_events = pd.DataFrame({"product_id": ["P1", "P999"]})
        with self.assertRaises(ValueError):
            data._validate_references(products, broken_events)

        with self.assertRaises(ValueError):
            data._validate_references(pd.DataFrame(columns=["id", "name"]), valid_events)

        with self.assertRaises(InsufficientDataError):
            data._validate_references(products, pd.DataFrame({"other": [1]}))

    def test_validate_report_structure_external_and_inventory(self):
        # Fuente externa válida con advertencia de columna opcional faltante
        df = pd.DataFrame(
            {
                "id": ["P1", "P2"],
                "name": ["Martillo", "Clavo"],
                "stock": [10, 20],
                "unit_cost": [100.0, None],
            }
        )
        data = InventoryData.from_dataframe(df, {}, "products")
        report = data.validate()
        self.assertTrue(report["valid"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["row_count"], 2)
        self.assertTrue(any("unit_cost" in w for w in report["warnings"]))

        # Fuente externa inválida (falta columna requerida 'name')
        incomplete = InventoryData.from_dataframe(pd.DataFrame({"id": ["P1"]}), {}, "products")
        bad_report = incomplete.validate()
        self.assertFalse(bad_report["valid"])
        self.assertTrue(len(bad_report["errors"]) > 0)

        # Fuente conectada a Inventory (incluso con producto eliminado que mantiene historial)
        with Inventory(":memory:") as inv:
            inv.add_one("P1", "Taladro", attributes={"unit_cost": 1500})
            inv.receive_one("P1", 10)
            inv.add_one("P2", "Lija")
            inv.delete_one("P2")

            inv_data = InventoryData.from_inventory(inv)
            inv_report = inv_data.validate()
            self.assertTrue(inv_report["valid"], inv_report)
            self.assertEqual(inv_report["errors"], [])
            self.assertGreater(inv_report["row_count"], 0)


class TestFilterAndProjectionOnDataFrame(unittest.TestCase):
    def setUp(self):
        raw = pd.DataFrame(
            {
                "id": ["P1", "P2", "P3", "P4"],
                "name": ["Martillo (Pro)", "Clavos 2+", "Taladro", "Sierra"],
                "category": ["Herramientas", "Fijaciones", "Herramientas", None],
                "stock": [10, 50, 0, 15],
                "unit_cost": [100.0, 5.0, 500.0, None],
                "attributes": [
                    {"brand": "Bosch", "weight": 2},
                    {"brand": "Generic"},
                    {"brand": "Makita", "weight": 4},
                    {},
                ],
            }
        )
        self.data = InventoryData.from_dataframe(raw, {}, "products")

    def test_comparison_membership_contains_and_exists_filters(self):
        # $eq y $gte
        res = self.data.get_products(Filter({"category": "Herramientas", "stock": {"$gte": 5}}))
        self.assertEqual(res["id"].tolist(), ["P1"])

        # $ne con valor y con None
        res_ne = self.data.get_products(Filter({"category": {"$ne": "Herramientas"}}))
        self.assertEqual(res_ne["id"].tolist(), ["P2"])

        res_null = self.data.get_products(Filter({"category": {"$eq": None}}))
        self.assertEqual(res_null["id"].tolist(), ["P4"])

        # $in / $nin
        res_in = self.data.get_products(Filter({"id": {"$in": ["P2", "P4"]}}))
        self.assertEqual(res_in["id"].tolist(), ["P2", "P4"])

        res_nin = self.data.get_products(Filter({"id": {"$nin": ["P2", "P4"]}}))
        self.assertEqual(res_nin["id"].tolist(), ["P1", "P3"])

        # $contains con caracteres especiales de regex (+ y paréntesis)
        res_plus = self.data.get_products(Filter({"name": {"$contains": "2+"}}))
        self.assertEqual(res_plus["id"].tolist(), ["P2"])

        res_paren = self.data.get_products(Filter({"name": {"$contains": "(Pro)"}}))
        self.assertEqual(res_paren["id"].tolist(), ["P1"])

        # $exists en columna normal y en attributes.*
        res_exists = self.data.get_products(Filter({"unit_cost": {"$exists": False}}))
        self.assertEqual(res_exists["id"].tolist(), ["P4"])

        res_attr = self.data.get_products(Filter({"attributes.weight": {"$gt": 2}}))
        self.assertEqual(res_attr["id"].tolist(), ["P3"])

        res_attr_exists = self.data.get_products(Filter({"attributes.brand": {"$exists": False}}))
        self.assertEqual(res_attr_exists["id"].tolist(), ["P4"])

    def test_logical_and_or_filters(self):
        flt = Filter(
            {
                "$or": [
                    {"stock": {"$eq": 0}},
                    {"$and": [{"category": "Fijaciones"}, {"stock": {"$gt": 20}}]},
                ]
            }
        )
        res = self.data.get_products(flt)
        self.assertEqual(res["id"].tolist(), ["P2", "P3"])

    def test_projection_inclusion_exclusion_and_errors(self):
        inc = self.data.get_products(projection=Projection({"name": 1, "stock": 1}))
        self.assertEqual(inc.columns.tolist(), ["name", "stock"])
        self.assertEqual(len(inc), 4)

        inc_attr = self.data.get_products(projection=Projection({"id": 1, "attributes.brand": 1}))
        self.assertEqual(inc_attr.columns.tolist(), ["id", "attributes.brand"])
        self.assertEqual(inc_attr["attributes.brand"].iloc[:3].tolist(), ["Bosch", "Generic", "Makita"])
        self.assertTrue(pd.isna(inc_attr["attributes.brand"].iloc[3]))

        exc = self.data.get_products(projection=Projection({"attributes": 0, "unit_cost": 0}))
        self.assertNotIn("attributes", exc.columns)
        self.assertNotIn("unit_cost", exc.columns)
        self.assertIn("id", exc.columns)

        with self.assertRaises(InvalidProjectionError):
            self.data.get_products(projection=Projection({"no_existe": 1}))

        with self.assertRaises(InvalidProjectionError):
            self.data.get_products(
                projection=Projection(
                    {col: 0 for col in self.data.get_products().columns}
                )
            )


class TestIntegrationWithStatistics(unittest.TestCase):
    def test_external_sales_dataframe_works_with_statistics(self):
        sales_df = pd.DataFrame(
            {
                "sku": ["A01", "A01", "B02"],
                "fecha": ["2026-03-02", "2026-03-05", "2026-03-06"],
                "cantidad": [10, 5, 2],
                "precio": [100.0, 100.0, 50.0],
            }
        )
        data = InventoryData.from_dataframe(
            sales_df,
            {"sku": "product_id", "fecha": "timestamp", "cantidad": "quantity", "precio": "unit_price"},
            "sales",
        )
        stats = InventoryStatistics(data)

        top = stats.top_products("2026-03-01", "2026-03-31")
        self.assertEqual(top["product_id"].tolist(), ["A01", "B02"])
        self.assertEqual(top["units_sold"].tolist(), [15, 2])

        abc = stats.abc_analysis("2026-03-01", "2026-03-31")
        self.assertEqual(abc["product_id"].tolist(), ["A01", "B02"])
        self.assertAlmostEqual(abc.loc[0, "revenue"], 1500.0)
        self.assertEqual(abc.loc[0, "abc_class"], "A")

    def test_external_products_csv_works_with_inventory_value(self):
        csv_content = "id,name,stock,unit_cost\nP1,Taladro,4,2500\nP2,Mecha,10,100\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "products.csv"
            path.write_text(csv_content, encoding="utf-8")
            data = InventoryData.from_csv(str(path), {}, "products")
            stats = InventoryStatistics(data)
            val = stats.inventory_value()
            self.assertEqual(val["product_id"].tolist(), ["P1", "P2"])
            self.assertAlmostEqual(val["inventory_value"].sum(), 11000.0)


if __name__ == "__main__":
    unittest.main()
