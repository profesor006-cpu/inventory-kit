#Pruebas automáticas de las transacciones (Si algo falla a mitad de la operación, NO debe quedar en la BD)
import os
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock

from inventorykit import (
    InsufficientStockError,
    Inventory,
    ProductAlreadyExistsError,
    ProductNotFoundError,
    StockLeftError,
)


class TestTransactions(unittest.TestCase):
    """Pruebas originales de rollback y atomicidad unitaria."""

    def setUp(self):
        self.inv = Inventory()

    def tearDown(self):
        self.inv.close()

    def test_add_rolls_back_if_event_insert_fails(self):
        with mock.patch.object(
            self.inv._storage, "_insert_event", side_effect=RuntimeError("fallo simulado")
        ):
            with self.assertRaises(RuntimeError):
                self.inv.add("TOR-001", "Tornillos")

        self.assertEqual(self.inv.list_products(), [])
        with self.assertRaises(ProductNotFoundError):
            self.inv.history("TOR-001")

        self.inv.add("TOR-001", "Tornillos")
        self.assertEqual(len(self.inv.history("TOR-001")), 1)

    def test_deleted_rolls_back_if_event_insert_fails(self):
        self.inv.add("TOR-001", "Tornillos")
        with mock.patch.object(
            self.inv._storage, "_insert_event", side_effect=RuntimeError("Fallo simulado")
        ):
            with self.assertRaises(RuntimeError):
                self.inv.delete("TOR-001")

        self.assertEqual(self.inv.get("TOR-001").name, "Tornillos")
        self.assertEqual(len(self.inv.history("TOR-001")), 1)


class TestBatchOperations(unittest.TestCase):
    """Nuevas pruebas unitarias para la Tarea T05: operaciones _many y atomicidad."""

    def setUp(self):
        self.inv = Inventory()

    def tearDown(self):
        self.inv.close()

    def test_add_many_success_and_preserves_order(self):
        items = [
            {"id": "P01", "name": "Martillo", "category": "Herramientas"},
            {"id": "P02", "name": "Clavos", "attributes": {"size": "2 inch"}},
            {"id": "P03", "name": "Cinta Métrica"},
        ]
        created = self.inv.add_many(items)
        self.assertEqual(len(created), 3)
        self.assertEqual([p.id for p in created], ["P01", "P02", "P03"])
        self.assertEqual(self.inv.get_one("P01").name, "Martillo")
        self.assertEqual(self.inv.get_one("P02").attributes["size"], "2 inch")
        self.assertEqual(len(self.inv.history("P01")), 1)

    def test_add_many_rollback_on_duplicate_in_same_batch(self):
        items = [
            {"id": "P01", "name": "Martillo"},
            {"id": "P01", "name": "Martillo Repetido"},
        ]
        with self.assertRaises(ValueError):
            self.inv.add_many(items)

        with self.assertRaises(ProductNotFoundError):
            self.inv.get_one("P01")

    def test_add_many_rollback_on_existing_product_in_database(self):
        self.inv.add_one("P01", "Martillo")
        batch = [
            {"id": "P02", "name": "Pala"},
            {"id": "P01", "name": "Martillo Otra Vez"},  # Fallará aquí
        ]
        with self.assertRaises(ProductAlreadyExistsError):
            self.inv.add_many(batch)

        # P02 no debe haberse guardado debido al rollback atómico
        with self.assertRaises(ProductNotFoundError):
            self.inv.get_one("P02")

    def test_get_many_preserves_order_and_duplicates(self):
        self.inv.add_one("A", "Producto A")
        self.inv.add_one("B", "Producto B")
        res = self.inv.get_many(["B", "A", "B"])
        self.assertEqual([p.id for p in res], ["B", "A", "B"])

    def test_get_many_fails_if_any_product_not_found(self):
        self.inv.add_one("A", "Producto A")
        with self.assertRaises(ProductNotFoundError):
            self.inv.get_many(["A", "INEXISTENTE"])

    def test_receive_many_success_and_atomic_rollback(self):
        self.inv.add_one("A", "Producto A")
        self.inv.add_one("B", "Producto B")

        # Inserción por lotes exitosa
        self.inv.receive_many(
            [
                {"id": "A", "quantity": 10},
                {"id": "B", "quantity": 20},
            ]
        )
        self.assertEqual(self.inv.stock("A"), 10)
        self.assertEqual(self.inv.stock("B"), 20)

        # Lote que falla en el segundo elemento: cantidad inválida
        with self.assertRaises(ValueError):
            self.inv.receive_many(
                [
                    {"id": "A", "quantity": 5},
                    {"id": "B", "quantity": -3},
                ]
            )

        # Los 5 de A no deben haberse acreditado
        self.assertEqual(self.inv.stock("A"), 10)

    def test_remove_many_tracks_virtual_balance_preventing_oversell(self):
        self.inv.add_one("A", "Producto A")
        self.inv.receive_one("A", 10)

        # El lote pide retirar 6 y luego 5 del mismo producto (total 11 > 10)
        with self.assertRaises(InsufficientStockError):
            self.inv.remove_many(
                [
                    {"id": "A", "quantity": 6},
                    {"id": "A", "quantity": 5},
                ]
            )

        # El stock debe permanecer intacto en 10
        self.assertEqual(self.inv.stock("A"), 10)

    def test_remove_many_success(self):
        self.inv.add_one("A", "Producto A")
        self.inv.add_one("B", "Producto B")
        self.inv.receive_many(
            [
                {"id": "A", "quantity": 10},
                {"id": "B", "quantity": 15},
            ]
        )

        events = self.inv.remove_many(
            [
                {"id": "A", "quantity": 4},
                {"id": "A", "quantity": 3},
                {"id": "B", "quantity": 5},
            ]
        )
        self.assertEqual(len(events), 3)
        self.assertEqual(self.inv.stock("A"), 3)
        self.assertEqual(self.inv.stock("B"), 10)

    def test_delete_many_success_and_rollback_if_stock_left(self):
        self.inv.add_one("A", "Producto A")
        self.inv.add_one("B", "Producto B")
        self.inv.receive_one("B", 5)

        # B tiene stock, no se puede eliminar
        with self.assertRaises(StockLeftError):
            self.inv.delete_many(["A", "B"])

        # Como falló B, A no debe haberse eliminado
        self.assertEqual(self.inv.get_one("A").name, "Producto A")
        self.assertEqual(self.inv.get_one("B").name, "Producto B")


class TestConcurrency(unittest.TestCase):
    """Pruebas originales de concurrencia y bloqueo en SQLite."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "test.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_second_writer_cannot_start_while_first_holds_the_lock(self):
        with Inventory(self.path) as inv1, Inventory(self.path) as inv2:
            inv1.add("TOR-001", "Tornillos")
            inv1.receive("TOR-001", 10)
            inv2._storage.conn.execute("PRAGMA busy_timeout = 100")
            inv1._storage._begin_write()
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    inv2.remove("TOR-001", 5)
            finally:
                inv1._storage._rollback()

            self.assertEqual(inv2.stock("TOR-001"), 10)
            inv2.remove("TOR-001", 5)
            self.assertEqual(inv2.stock("TOR-001"), 5)

    def test_concurrent_removes_never_oversell(self):
        with Inventory(self.path) as inv:
            inv.add("TOR-001", "Tornillos")
            inv.receive("TOR-001", 10)

        threads_count = 5
        barrier = threading.Barrier(threads_count)
        res = []

        def worker():
            with Inventory(self.path) as inv:
                barrier.wait()
                try:
                    inv.remove("TOR-001", 3)
                    res.append("ok")
                except InsufficientStockError:
                    res.append("insufficient")
                except Exception as error:
                    res.append(f"Error: {error!r}")

        threads = [threading.Thread(target=worker) for _ in range(threads_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        self.assertEqual(
            sorted(res), ["insufficient", "insufficient", "ok", "ok", "ok"]
        )
        with Inventory(self.path) as inv:
            self.assertEqual(inv.stock("TOR-001"), 1)
            self.assertEqual(len(inv.history("TOR-001")), 5)


if __name__ == "__main__":
    unittest.main()