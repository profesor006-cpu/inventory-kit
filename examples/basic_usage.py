from pathlib import Path
from tempfile import TemporaryDirectory
from inventorykit import Filter, Inventory, InventoryData, InventoryStatistics, Projection, Sort, InsufficientStockError

with TemporaryDirectory() as directory:
    db = Path(directory) / "demo_negocio.db"
    with Inventory(db) as inv:
        inv.add_one("TOR-001", "Tornillos", category="Ferretería",
                    attributes={"location": "B15", "unit_cost": 10})
        inv.add_one("MAR-001", "Martillo", attributes={"location": "A02", "unit_cost": 150})
        inv.receive_one("TOR-001", 100)
        inv.remove_one("TOR-001", 25, attributes={"reason": "sale", "unit_price": 20})
        print("Stock de tornillos:", inv.stock("TOR-001"))
        try:
            inv.remove_one("TOR-001", 500)
        except InsufficientStockError as error:
            print("Error esperado:", error)
        print("Historial:", [event.to_dict() for event in inv.history("TOR-001")])
        print("En B15:", inv.find(
            Filter({"attributes.location": "B15"}),
            Projection({"id": 1, "name": 1, "stock": 1}), Sort({"stock": -1})))
        print(InventoryStatistics(InventoryData.from_inventory(inv)).inventory_value())
    with Inventory(db) as inv:
        print("Tras reabrir, stock:", inv.stock("TOR-001"))
