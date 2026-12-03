
"""API pública de Inventory Kit."""

from .query import Filter, Projection, Sort
from .storage import SQLiteStorage
from .exceptions import ProductNotFoundError, ProductAlreadyExistsError, StockLeftError, InsufficientStockError
from .models import Product, InventoryEvent, EventType
import json
from .exceptions import InvalidFilterError, InvalidProjectionError, InvalidSortError

class Inventory:
    def __init__(self, path = ":memory:"):
        self._storage = SQLiteStorage(path)

# ----------------------------------------------------------------------
# Validaciones y conversiones auxiliares 
# ----------------------------------------------------------------------

    def _validate_text(self, value: str, field: str) -> str:
        if type(value) is not str:
            raise TypeError(f"El valor de {field} no es/son strings")
        if not value.strip():
            raise ValueError(f"El valor de {field} es/son campos vacios")
        if value != value.strip():
            raise ValueError(f"El valor de {field} tiene/tienen espacio/s al inicio o final")
        return value

    def _validate_quantity(self, quantity: int) -> int:
         if type(quantity) is not int:
             raise TypeError("La cantidad no es de tipo int")
         if quantity <= 0:
             raise ValueError("La cantidad es igual o menor a 0")
         return quantity

    def _validate_optional_text(self, value, field:str):
        #Para los campos opcionales: Se asegura que sea None o string, otro tipo es TypeError
        if value is None:
            return None
        if type(value) is not str:
            raise TypeError(f"El valor de {field} debe ser un string o None")
        return value

    def _validate_attributes(self, attributes) -> dict:
        if attributes is None: #No le dieron atributos
            return {}
        if type(attributes) is not dict: #No me dieron un diccionario -> Error.
            raise TypeError("Attributes debe ser un diccionario")
        for key in attributes: #Las claves de los atributos deben ser strings no vacios
            if type(key) is not str:
                raise TypeError("Las claves de los atributos deben ser un string")
            if not key.strip():
                raise ValueError("Las claves de los atributos no pueden estar vacías")
        try: #Vemos si se puede guardar como JSON
            json.dumps(attributes, allow_nan = False)  
        except (TypeError, ValueError):
            raise ValueError("Attributes contiene valores que no se pueden guardar como JSON")
        return attributes
    
    def _require_product(self, product_id: str) -> tuple:
        resultado = self._storage._get_product(product_id)
        if resultado is None:
            raise ProductNotFoundError(f"El producto de id: {product_id} no existe")
        return resultado

    #Convierte una tupla de la BD a un Product
    def _row_to_product(self, row: tuple) -> Product:
        product_id, name, category, description, attributes_json = row
        attributes = json.loads(attributes_json)if isinstance(attributes_json, str) else attributes_json
        return Product(product_id, name, category, description, attributes)

    #Convierte una tupla de la bd en un InventoryEvent
    def _row_to_event(self, row: tuple) -> InventoryEvent:
        event_id, product_id, event_type, quantity, timestamp = row
        return InventoryEvent(event_id, product_id, event_type, quantity, timestamp)

    def _rows_to_products(self, rows: list) -> list[Product]:
        return [self._row_to_product(row) for row in rows]

    def _rows_to_events(self, rows: list) -> list[InventoryEvent]:
        return [self._row_to_event(row) for row in rows]

    def _rows_to_dicts(self, rows: list) -> list[dict]:
        if not rows:
            return []
        result = []
        for row in rows:
            item = dict(row)
            if isinstance(item.get("attributes"), str):
                try:
                    item["attributes"] = json.loads(item["attributes"])
                except ValueError:
                    item["attributes"] = {}
            result.append(item)
        return result

# ----------------------------------------------------------------------
# Coordinadores de transacciones atómicas 
# ----------------------------------------------------------------------

    def _execute_transaction(self, operation, *args, **kwargs):
        """Ejecuta una función dentro de una transacción atómica protegida por BEGIN IMMEDIATE."""
        self._storage._begin_write()
        try:
            result = operation(*args, **kwargs)
            self._storage._commit()
            return result
        except BaseException:
            self._storage._rollback()
            raise

    def _execute_batch(self, operation, items: list) -> list:
        """Aplica una operación sobre una lista de elementos dentro de una única transacción."""
        if not isinstance(items, list):
            raise TypeError("El argumento del lote debe ser una lista")
        self._storage._begin_write()
        try:
            results = [operation(item) for item in items]
            self._storage._commit()
            return results
        except BaseException:
            self._storage._rollback()
            raise

# ----------------------------------------------------------------------
# Primitivas internas (Sin commit ni rollback por separado)
# ----------------------------------------------------------------------

    def _add_internal(
        self,
        id: str,
        name: str,
        category: str | None = None,
        description: str | None = None,
        attributes: dict | None = None,
    ) -> Product:
        id = self._validate_text(id, "id")
        name = self._validate_text(name, "name")
        category = self._validate_optional_text(category, "category")
        description = self._validate_optional_text(description, "description")
        attributes = self._validate_attributes(attributes)

        if self._storage._product_exists(id):
            raise ProductAlreadyExistsError(f"El id {id!r} ya está en uso")

        self._storage._insert_product(id, name, category, description, attributes)
        self._storage._insert_event(id, EventType.PRODUCT_CREATED, 0)
        return Product(id, name, category, description, dict(attributes))


    def _receive_internal(
        self,
        id: str,
        quantity: int,
        attributes: dict | None = None,
    ) -> InventoryEvent:
        id = self._validate_text(id, "id")
        quantity = self._validate_quantity(quantity)
        attributes = self._validate_attributes(attributes)
        self._require_product(id)

        event_id = self._storage._insert_event(id, EventType.STOCK_RECEIVED, quantity)
        return self._row_to_event(self._storage._get_event(event_id))


    def _remove_internal(
        self,
        id: str,
        quantity: int,
        attributes: dict | None = None,
        current_balance: int | None = None,
    ) -> InventoryEvent:
        id = self._validate_text(id, "id")
        quantity = self._validate_quantity(quantity)
        attributes = self._validate_attributes(attributes)
        self._require_product(id)

        available = (
            current_balance
            if current_balance is not None
            else self._storage._calculate_stock(id)
        )
        if quantity > available:
            raise InsufficientStockError(
                f"Stock insuficiente para {id!r}: hay {available} y se pidieron {quantity}"
            )

        # Aquí pasamos attributes para que se guarden reason="sale", unit_price, etc.
        event_id = self._storage._insert_event(id, EventType.STOCK_REMOVED, quantity, attributes)
        return self._row_to_event(self._storage._get_event(event_id))


    def _delete_internal(self, id: str) -> InventoryEvent:
        id = self._validate_text(id, "id")
        self._require_product(id)

        if self._storage._calculate_stock(id) > 0:
            raise StockLeftError(f"El producto {id!r} todavía tiene stock")

        self._storage._deactivate_product(id)
        event_id = self._storage._insert_event(id, EventType.PRODUCT_DELETED, 0)
        return self._row_to_event(self._storage._get_event(event_id))

# -----------------------------------------------------------------------
# Operaciones públicas individuales (_one)
# -----------------------------------------------------------------------

    def add_one(
        self,
        id: str,
        name: str,
        *,
        category: str | None = None,
        description: str | None = None,
        attributes: dict | None = None,
    ) -> Product:
        """Registra un producto nuevo asegurando atomicidad transaccional."""
        return self._execute_transaction(
            self._add_internal, 
            id, 
            name, 
            category=category, 
            description=description, 
            attributes=attributes,
        )        

    def get_one(self, id: str) -> Product:
        id = self._validate_text(id, "id")
        row = self._storage._get_product(id)
        if row is None:
            raise ProductNotFoundError(f"El producto con id {id!r} no existe")
        return self._row_to_product(row)

    def receive_one(self, id: str, quantity: int) -> InventoryEvent:
        """Registra una entrada de mercadería, validando antes de modificar la BD"""
        id = self._validate_text(id, "id")
        quantity = self._validate_quantity(quantity)
        self._storage._begin_write()
        try:
            self._require_product(id)
            event_id = self._storage._insert_event(id, EventType.STOCK_RECEIVED, quantity)
            self._storage._commit()
        except BaseException:
                 self._storage._rollback()
                 raise   
        return self._row_to_event(self._storage._get_event(event_id))

    def remove_one(
            self, 
            id: str, 
            quantity: int, 
            attributes: dict | None = None
        ) -> InventoryEvent:
        """Registra una salida de mercadería asegurando atomicidad transaccional.""" 
        return self._execute_transaction(self._remove_internal, id, quantity, attributes=attributes)
    
    """
        #Registra una salida de mercadería, validando antes de cambiar la BD
        id = self._validate_text(id, "id")
        quantity = self._validate_quantity(quantity)
        #Hacemos write lock para asegurarnos que no hayan errores
        self._storage._begin_write()
        try:
            self._require_product(id)
            available = self._storage._calculate_stock(id)
            #Si se pide quitar más de lo que hay guardado, se rechaza y hace rollback
            if quantity > available:
                raise InsufficientStockError(
                    f"Stock insuficiente para {id!r}: hay {available} y se pidieron {quantity}")
            event_id = self._storage._insert_event(id, EventType.STOCK_REMOVED, quantity)
            self._storage._commit()
        except BaseException:
            self._storage._rollback()
            raise
        return self._row_to_event(self._storage._get_event(event_id))
    """

    def delete_one(self, id: str) -> InventoryEvent:
        return self._execute_transaction(self._delete_internal, id)

# ----------------------------------------------------------------------
# Consultas y utilidades existentes (Línea base v1.0)
# ----------------------------------------------------------------------

    def stock(self, id: str) -> int:
        id = self._validate_text(id, "id")
        res = self._storage._get_product(id)
        if res is None:
            raise ProductNotFoundError("El producto no existe en la base de datos.")  
        return self._storage._calculate_stock(id)
    
    """
    def get_one(self, id: str) -> Product:
        id = self._validate_text(id, "id")
        #El get solo devuelve productos activos
        row = self._storage._get_product(id)
        if row is None: #No existe en la BD un producto con ese id
            raise ProductNotFoundError(f"El producto de id: {id} no existe")
        return self._row_to_product(row)
    """

    def delete_one(self, id: str) -> InventoryEvent:
        id = self._validate_text(id, "id")
        self._storage._begin_write()
        res = self._storage._get_product(id)
        try:
            self._require_product(id)
            if self._storage._calculate_stock(id) > 0:
                        raise StockLeftError(f"El producto {id!r} todavía tiene stock")
            self._storage._deactivate_product(id)
            event_id = self._storage._insert_event(id, EventType.PRODUCT_DELETED, 0)
            self._storage._commit()
        except BaseException:
            self._storage._rollback()
            raise
        return self._row_to_event(self._storage._get_event(event_id))

                   
    def history(self, id: str) -> list[InventoryEvent]:
        id = self._validate_text(id, "id")
        if not self._storage._product_exists(id):
                    raise ProductNotFoundError(f"El producto de id: {id} nunca existió")  
        rows = self._storage._get_history(id)
        events = []
        for row in rows:
            events.append(self._row_to_event(row))
        return events

    def close(self) -> None:
        self._storage.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

# Métodos compatibles con v1.0 para compatibilidad hacia atrás

    def add(self, id: str, name: str, *, category=None, description=None, attributes=None):
        return self.add_one(
            id, name, category=category, description=description, attributes=attributes
        )

    def get(self, id: str):
        return self.get_one(id)


    def receive(self, id: str, quantity: int):
        return self.receive_one(id, quantity)


    def remove(self, id: str, quantity: int):
        return self.remove_one(id, quantity)


    def delete(self, id: str):
        return self.delete_one(id)


    def list_products(self):
        rows = self._storage._list_products()
        return self._rows_to_products(rows)

# ----------------------------------------------------------------------
# Operaciones públicas por lote (_many)
# ----------------------------------------------------------------------

    def add_many(self, products: list[dict]) -> list[Product]:
            if not isinstance(products, list):
                raise TypeError("products debe ser una lista de diccionarios")
            
            # Validación previa de IDs duplicados en el propio lote de entrada
            seen_ids = set()
            for p in products:
                if not isinstance(p, dict):
                    raise TypeError("Cada elemento de products debe ser un diccionario")
                prod_id = p.get("id")
                if prod_id in seen_ids:
                    raise ValueError(f"ID duplicado dentro del mismo lote de entrada: {prod_id!r}")
                seen_ids.add(prod_id)

            def _batch_add(items):
                created = []
                for item in items:
                    prod = self._add_internal(
                        id=item["id"],
                        name=item["name"],
                        category=item.get("category"),
                        description=item.get("description"),
                        attributes=item.get("attributes"),
                    )
                    created.append(prod)
                return created

            return self._execute_transaction(_batch_add, products)
    
    def get_many(self, ids: list[str]) -> list[Product]:
        if not isinstance(ids, list):
            raise TypeError("ids debe ser una lista de strings")
        for item_id in ids:
            self._validate_text(item_id, "id")
        return [self.get_one(item_id) for item_id in ids]

    def delete_many(self, ids: list[str]) -> list[InventoryEvent]:
        if not isinstance(ids, list):
            raise TypeError("ids debe ser una lista de strings")

        def _batch_delete(items):
            events = []
            for item_id in items:
                ev = self._delete_internal(item_id)
                events.append(ev)
            return events

        return self._execute_transaction(_batch_delete, ids)

    def receive_many(self, movements: list[dict]) -> list[InventoryEvent]:
        if not isinstance(movements, list):
            raise TypeError("movements debe ser una lista de diccionarios")

        def _batch_receive(items):
            events = []
            for m in items:
                if not isinstance(m, dict):
                    raise TypeError("Cada movimiento debe ser un diccionario")
                ev = self._receive_internal(
                    id=m["id"],
                    quantity=m["quantity"],
                    attributes=m.get("attributes"),
                )
                events.append(ev)
            return events

        return self._execute_transaction(_batch_receive, movements)

    def remove_many(self, movements: list[dict]) -> list[InventoryEvent]:
        if not isinstance(movements, list):
            raise TypeError("movements debe ser una lista de diccionarios")

        def _batch_remove(items):
            # Saldo virtual proyectado en memoria para detectar sobreventas en lotes con productos repetidos
            virtual_balances: dict[str, int] = {}
            events = []
            for m in items:
                if not isinstance(m, dict):
                    raise TypeError("Cada movimiento debe ser un diccionario")
                prod_id = self._validate_text(m["id"], "id")
                qty = self._validate_quantity(m["quantity"])

                if prod_id not in virtual_balances:
                    self._require_product(prod_id)
                    virtual_balances[prod_id] = self._storage._calculate_stock(prod_id)

                current_bal = virtual_balances[prod_id]
                ev = self._remove_internal(
                    prod_id, qty, m.get("attributes"), current_balance=current_bal
                )
                virtual_balances[prod_id] -= qty
                events.append(ev)
            return events

        return self._execute_transaction(_batch_remove, movements)

# ----------------------------------------------------------------------
# Otros
# -----------------------------------------------------------------------

    # Actualiza un solo producto que coincida con el filtro, dentro de una transacción.
    def update_one(self, filter: Filter, changes: dict) -> int:
        self._validate_query(filter, None, None)
        self._validate_update(changes)

        def operation():
            rows = self._storage._find_products(
                filter=filter,
                projection=Projection({"id": 1}),
                limit=1
            )

            if not rows:
                return 0

            product_id = rows[0]["id"]
            return self._update_internal(product_id, changes)

        return self._execute_transaction(operation)

    # Actualiza todos los productos que coincidan con el filtro, dentro de una única transacción.
    def update_many(self, filter: Filter, changes: dict) -> int:
        self._validate_query(filter, None, None)
        self._validate_update(changes)

        def operation():
            rows = self._storage._find_products(
                filter=filter,
                projection=Projection({"id": 1})
            )

            updated = 0

            for row in rows:
                updated += self._update_internal(row["id"], changes)

            return updated

        return self._execute_transaction(operation)


    def stock_at(self, id: str, timestamp: str) -> int:
        pass

   
    def adjust_stock(self, id: str, actual_quantity: int) -> InventoryEvent | None:
        id = self._validate_text(id, "id")
        self._validate_stock_adjustment(actual_quantity)
        return self._adjust_stock_internal(id, actual_quantity)

    def set_minimum_stock(self, id: str, quantity: int) -> Product:
        id = self._validate_text(id, "id")

        if type(quantity) is not int or quantity < 0:
            raise ValueError("El stock mínimo debe ser un entero mayor o igual a cero.")

        product = self.get_one(id)
        attributes = dict(product.attributes)
        attributes["minimum_stock"] = quantity

        self._storage.conn.execute(
            "UPDATE products SET attributes = ? WHERE id = ? AND active = 1",
            (json.dumps(attributes), id)
        )

        return self.get_one(id)

    def low_stock(self) -> list[dict]:
        products = self._storage._list_products()
        result = []

        for row in products:
            product = self._row_to_product(row)

            if "minimum_stock" not in product.attributes:
                continue

            minimum = product.attributes["minimum_stock"]
            current = self._storage._calculate_stock(product.id)

            if current <= minimum:
                result.append({
                    "product": product,
                    "stock": current,
                    "minimum_stock": minimum
                })

        return result


    def find(self, filter: Filter | None = None, projection: Projection | None = None, sort: Sort | None = None, *, limit: int | None = None, skip: int = 0, include_inactive: bool = False) -> list[dict]:
        self._validate_query(filter, projection, sort)
        self._validate_pagination(limit, skip)

        rows = self._storage._find_products(
        filter,
        projection,
        sort,
        limit,
        skip,
        include_inactive
        )

        return self._rows_to_dicts(rows)

    def find_one(self, filter: Filter | None = None, projection: Projection | None = None, sort: Sort | None = None, *, include_inactive: bool = False) -> dict | None:
        rows = self.find(
        filter,
        projection,
        sort,
        limit=1,
        include_inactive=include_inactive
        )

        return rows[0] if rows else None

    def find_events(self, filter: Filter | None = None, projection: Projection | None = None, sort: Sort | None = None, *, limit: int | None = None, skip: int = 0) -> list[dict]:
        self._validate_query(filter, projection, sort)
        self._validate_pagination(limit, skip)

        rows = self._storage._find_events(
        filter,
        projection,
        sort,
        limit,
        skip
        )
        return self._rows_to_dicts(rows) if rows is not None else []

    def find_event(self, filter: Filter | None = None, projection: Projection | None = None, sort: Sort | None = None) -> dict | None:
        rows = self.find_events(
        filter,
        projection,
        sort,
        limit=1
        )

        return rows[0] if rows else None

    def count_products(self, filter: Filter | None = None, *, include_inactive: bool = False) -> int:
        self._validate_query(filter, None, None)

        return self._storage._count_products(
        filter,
        include_inactive
        )

    def count_events(self, filter: Filter | None = None) -> int:
        self._validate_query(filter, None, None)

        return self._storage._count_events(filter)

    def _validate_query(self, filter: Filter | None, projection: Projection | None, sort: Sort | None) -> None:
        if filter is not None and not isinstance(filter, Filter):
            raise InvalidFilterError("Filtro inválido")

        if projection is not None and not isinstance(
        projection, Projection):
            raise InvalidProjectionError("Proyección inválida")

        if sort is not None and not isinstance(sort, Sort):
            raise InvalidSortError("Ordenamiento inválido")

    def _validate_pagination(self, limit: int | None, skip: int) -> None:
        if limit is not None:
            if type(limit) is not int or limit < 0:
                raise ValueError("Limit inválido")

        if type(skip) is not int or skip < 0:
            raise ValueError("Skip inválido")

# -------------------------------------------------------------------------
# Métodos reservados para fases posteriores
# -------------------------------------------------------------------------

    def stock_at(self, id: str, timestamp: str) -> int:
        pass

    def adjust_stock(self, id: str, actual_quantity: int) -> InventoryEvent | None:
        id = self._validate_text(id, "id")
        self._validate_stock_adjustment(actual_quantity)
        return self._adjust_stock_internal(id, actual_quantity)

    def set_minimum_stock(self, id: str, quantity: int) -> Product:
        id = self._validate_text(id, "id")

        if type(quantity) is not int or quantity < 0:
            raise ValueError("El stock mínimo debe ser un entero mayor o igual a cero.")

        product = self.get_one(id)
        attributes = dict(product.attributes)
        attributes["minimum_stock"] = quantity

        self._storage.conn.execute(
            "UPDATE products SET attributes = ? WHERE id = ? AND active = 1",
            (json.dumps(attributes), id)
        )

        return self.get_one(id)

    def low_stock(self) -> list[dict]:
        products = self._storage._list_products()
        result = []

        for row in products:
            product = self._row_to_product(row)

            if "minimum_stock" not in product.attributes:
                continue

            minimum = product.attributes["minimum_stock"]
            current = self._storage._calculate_stock(product.id)

            if current <= minimum:
                result.append({
                    "product": product,
                    "stock": current,
                    "minimum_stock": minimum
                })

        return result

    # Valida los campos y atributos permitidos antes de realizar una actualización.
    def _validate_update(self, changes: dict) -> None:
        if type(changes) is not dict:
            raise TypeError("Los cambios deben ser un diccionario")

        if not changes:
            raise ValueError("Debe especificar al menos un cambio")

        allowed_fields = {
            "name",
            "category",
            "description",
            "$set",
            "$unset"
        }

        for field in changes:
            if type(field) is not str:
                raise TypeError("Los nombres de los campos deben ser strings")

            if field not in allowed_fields:
                raise ValueError(f"Campo de actualización no permitido: {field!r}")

        # Validar campos principales.
        if "name" in changes:
            self._validate_text(changes["name"], "name")

        if "category" in changes:
            self._validate_optional_text(changes["category"], "category")

        if "description" in changes:
            self._validate_optional_text(changes["description"], "description")

        # Validar $set.
        set_attributes = changes.get("$set", {})

        if type(set_attributes) is not dict:
            raise TypeError("$set debe contener un diccionario")

        self._validate_attributes(set_attributes)

        # Validar $unset.
        unset_attributes = changes.get("$unset", {})

        if type(unset_attributes) is not dict:
            raise TypeError("$unset debe contener un diccionario")

        for key in unset_attributes:
            if type(key) is not str:
                raise TypeError("Las claves de $unset deben ser strings")

            if not key.strip():
                raise ValueError("Las claves de $unset no pueden estar vacías")

        # Evitar establecer y eliminar el mismo atributo a la vez.
        duplicated = set(set_attributes) & set(unset_attributes)

        if duplicated:
            raise ValueError(
                f"No se puede usar $set y $unset sobre los mismos atributos: {duplicated}"
            )

        if not changes or (
            not any(field in changes for field in ("name", "category", "description"))
            and not set_attributes
            and not unset_attributes
        ):
            raise ValueError("Debe especificar al menos un cambio efectivo")

    def _validate_pagination(self, limit: int | None, skip: int) -> None:
        pass
   

    def _validate_stock_adjustment(self, actual_quantity: int) -> None:
        if type(actual_quantity) is not int or actual_quantity < 0:
            raise ValueError(
                "La cantidad física debe ser un entero mayor o igual a cero."
            )

    def _adjust_stock_internal(self, id: str, actual_quantity: int) -> InventoryEvent | None:
        self._storage._begin_write()

        try:
            self._require_product(id)
            current = self._storage._calculate_stock(id)

            if actual_quantity == current:
                self._storage._commit()
                return None

    # Verifica que el producto exista y aplica los cambios en la base de datos.
            if actual_quantity > current:
                event_type = EventType.STOCK_ADJUSTED_IN
                difference = actual_quantity - current
            else:
                event_type = EventType.STOCK_ADJUSTED_OUT
                difference = current - actual_quantity

            event_id = self._storage._insert_event(
                id, event_type, difference
            )

            self._storage._commit()

        except BaseException:
            self._storage._rollback()
            raise

        return self._row_to_event(self._storage._get_event(event_id))

   
	
    def _update_internal(self, id: str, changes: dict) -> int:
        id = self._validate_text(id, "id")
        self._validate_update(changes)
        self._require_product(id)
        return self._storage._update_product(id, changes)

