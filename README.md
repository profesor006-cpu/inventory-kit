# Inventory Kit

Biblioteca de Python para desarrollar aplicaciones de gestión de inventarios con SQLite y análisis de datos con Pandas, sin escribir SQL ni implementar desde cero el control de existencias.

## Instalación

Requiere Python 3.10 o superior. Desde la raíz del repositorio:

```bash
python -m pip install -e .
```

## Uso

```python
from inventorykit import Filter, Inventory, InventoryData, InventoryStatistics, Projection, Sort

with Inventory(":memory:") as inv:
    inv.add_one("H001", "Taladro", category="Herramientas",
                attributes={"unit_cost": 2800, "minimum_stock": 10})
    inv.receive_one("H001", 50)
    inv.remove_one("H001", 12, attributes={"reason": "sale", "unit_price": 3500})
    print(inv.stock("H001"))  # 38
    print(inv.find(filter=Filter({"stock": {"$gte": 10}}),
                   projection=Projection({"name": 1, "stock": 1}),
                   sort=Sort({"stock": -1})))
    stats = InventoryStatistics(InventoryData.from_inventory(inv))
    print(stats.inventory_value())
```

Usá una ruta de archivo en lugar de `:memory:` para conservar los datos entre ejecuciones.

## Funcionalidades

- `Inventory`: altas, bajas lógicas, edición, entradas, salidas, operaciones por lote, ajustes físicos, stock mínimo e historial.
- `Filter`, `Projection`, `Sort`: consultas parametrizadas, selección de campos, ordenamiento y paginación.
- `InventoryData`: adaptación de inventarios, CSV, API JSON y DataFrames; normalización y validación de datos.
- `InventoryStatistics`: demanda, ventas por período, movimientos, evolución y rotación de stock, baja demanda, valor de inventario, ABC y reposición.

Para analizar catálogo y movimientos externos juntos, creá las dos fuentes con `from_csv`, `from_api` o `from_dataframe` y combinalas con `InventoryData.from_sources(productos, eventos)`. Cada fuente utiliza un mapeo explícito de columnas. `complete_history=True` solo corresponde cuando el historial de eventos realmente comienza con saldo cero. Las ventas aisladas no permiten reconstruir stock histórico.

Las salidas con `reason="sale"` representan ventas. Las métricas económicas requieren precios, costos y existencias suficientes; los datos desconocidos no se consideran cero.

## Arquitectura

- `inventorykit/inventory.py`: API pública y operaciones de inventario.
- `inventorykit/storage.py`: persistencia SQLite y transacciones.
- `inventorykit/query.py`: filtros, proyecciones, ordenamiento y compilación SQL.
- `inventorykit/models.py`: productos y eventos.
- `inventorykit/data.py`: fuentes y procesamiento de datos.
- `inventorykit/statistics.py`: análisis estadístico.
- `dashboard/`: aplicación de demostración con Streamlit.
- `examples/`, `ejemplo_ferreteria/`: ejemplos de utilización.
- `tests/`: pruebas automatizadas.

Las existencias se calculan a partir de los eventos registrados en SQLite. El motor no almacena una columna de stock mutable.

## Ejemplos y aplicación

```bash
python examples/basic_usage.py
python ejemplo_ferreteria/main.py
python -m streamlit run dashboard/app.py
```

El dashboard incluye un modo de demostración con datos sintéticos y un modo de inventario real. No debe confundirse el contenido simulado con datos de una base real.

## Pruebas

```bash
python -m unittest discover -s tests -v
```

## Alcance

Proyecto académico de inventario local. No incluye gestión de múltiples depósitos, autenticación, una API REST, reservas ni funciones ERP. SQLite es el almacenamiento del motor; las fuentes externas se utilizan para análisis.

## Integrantes

Matías Acuña, Lautaro Fernández, Evelyn Cardozo, Samuel Sánchez y Laura Ojeda.

Samsung Innovation Campus 2026.
