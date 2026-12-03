from inventorykit import (
    Filter,
    Inventory,
    InventoryData,
    InventoryStatistics,
    Projection,
    Sort,
)

with Inventory(":memory:") as inv:

    inv.add_one(
        "H001", "Taladro",
        category="Herramientas",
        attributes={"unit_cost": 2800}
    )

    inv.receive_one("H001", 50)
    inv.remove_one("H001", 12)

    products = inv.find(
        filter=Filter({"stock": {"$gte": 10}}),
        projection=Projection({"name": 1, "stock": 1}),
        sort=Sort({"stock": -1})
    )

    data = InventoryData.from_inventory(inv)
    stats = InventoryStatistics(data)

    print(products)
    print(stats.inventory_value())












