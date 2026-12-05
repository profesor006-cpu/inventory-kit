import sqlite3
import json
from typing import Any
from .query import Filter, Projection, Sort, _QueryCompiler

class SQLiteStorage:

    """Gestor de persistencia en SQLite para productos y eventos de inventario."""

    def __init__(self, path= ":memory:"):
        self.conn = sqlite3.connect(path, isolation_level=None)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()
        self._migrate_schema()

    
    def _create_tables(self):
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS products (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                category TEXT,
                description TEXT,
                attributes TEXT NOT NULL DEFAULT '{}'
            )"""
        )

        self.conn.execute(
    """CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY,
        product_id TEXT NOT NULL REFERENCES products(id),
        type TEXT NOT NULL CHECK (
            type IN (
                'PRODUCT_CREATED',
                'PRODUCT_DELETED',
                'STOCK_RECEIVED',
                'STOCK_REMOVED',
                'STOCK_ADJUSTED_IN',
                'STOCK_ADJUSTED_OUT'
            )
        ),
        quantity INTEGER NOT NULL,
        timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        attributes TEXT NOT NULL DEFAULT '{}',
        CHECK (
            (
                type IN ('PRODUCT_CREATED', 'PRODUCT_DELETED')
                AND quantity = 0
            )
            OR
            (
                type IN (
                    'STOCK_RECEIVED',
                    'STOCK_REMOVED',
                    'STOCK_ADJUSTED_IN',
                    'STOCK_ADJUSTED_OUT'
                )
                AND quantity > 0
            )
        )
    )"""
)
        self.conn.execute(
    """CREATE INDEX IF NOT EXISTS idx_events_product ON events(product_id, id)"""
)

        
    def close(self):
        self.conn.close()

    def _product_exists(self, product_id: str) -> bool:
        cursor = self.conn.execute(
                """SELECT name FROM products WHERE id = ?""",
                (product_id,))
        resultado = cursor.fetchone()
        if resultado is None:
            return False
        else:
            return True

    def _insert_product(self, product_id: str, name: str, category: str | None = None, description: str | None = None, attributes: dict[str, Any] | None = None) -> None:
        attributes_json = json.dumps(attributes if attributes is not None else {})
        self.conn.execute("""
                    INSERT INTO products (id, name, category, description, attributes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (product_id, name, category, description, attributes_json))
        

    def _insert_event(
        self,
        product_id: str,
        event_type: str,
        quantity: int,
        attributes: dict | None = None,
    ) -> int:
        attributes_json = json.dumps(attributes if attributes is not None else {})
        cursor = self.conn.execute(
            """INSERT INTO events (product_id, type, quantity, attributes) VALUES (?, ?, ?, ?)""",
            (product_id, event_type, quantity, attributes_json),
        )
        return cursor.lastrowid

    def _get_event(self, event_id: int) -> tuple[int, str, str, int, str, str] | None:
        cursor = self.conn.execute(
            """SELECT id, product_id, type, quantity, timestamp, attributes
                FROM events
                WHERE id = ?""", (event_id,))
        return cursor.fetchone()

    def _begin_write(self) -> None:
        self.conn.execute("BEGIN IMMEDIATE")

    def _commit(self) -> None:
        self.conn.commit()

    def _rollback(self) -> None:
        self.conn.rollback()

    
    def _calculate_stock(self, product_id: str) -> int:

        cursor = self.conn.execute("""
            SELECT COALESCE(SUM(CASE type
                WHEN 'STOCK_RECEIVED' THEN quantity
                WHEN 'STOCK_ADJUSTED_IN' THEN quantity
                WHEN 'STOCK_REMOVED' THEN -quantity
                WHEN 'STOCK_ADJUSTED_OUT' THEN -quantity
                ELSE 0
            END), 0)
            FROM events
            WHERE product_id = ?
        """, (product_id,))

        resultado = cursor.fetchone()
        return resultado[0] if resultado else 0


    def _get_product(self, product_id: str) -> tuple[str, str, str | None, str | None, str | None] | None:
        cursor = self.conn.execute("""SELECT id, name, category, description, attributes
                                    FROM products
                                    WHERE id = ?
                                    AND active = 1;""", (product_id,))
        return cursor.fetchone()


    def _list_products(self) -> list[tuple[str, str, str | None, str | None, str | None]]:
        cursor = self.conn.execute("""SELECT id, name, category, description, attributes
                                    FROM products
                                    WHERE active = 1
                                    ORDER BY id;""")
        resultado = cursor.fetchall()
        return resultado

    def _get_history(self, product_id: str) -> list[tuple[int, str, str, int, str, str]]:
        cursor = self.conn.execute("""SELECT id, product_id, type, quantity, timestamp, attributes
                                    FROM events
                                    WHERE product_id = ?
                                    ORDER BY id;""", (product_id,))
        resultado = cursor.fetchall()
        return resultado

    def _deactivate_product(self, product_id: str) -> int:
        cursor = self.conn.execute("""UPDATE products
                                    SET active = 0
                                    WHERE id = ?
                                    AND active = 1;""", 
                                    (product_id,))
        return cursor.rowcount

    def _find_products(self, filter: Filter | None = None, projection: Projection | None = None, sort: Sort | None = None, limit: int | None = None, skip: int = 0, include_inactive: bool = False) -> list[dict]:
        compiler = _QueryCompiler()

        sql, params = compiler._compile_query(
            entity="products",
            filter=filter,
            projection=projection,
            sort=sort,
            limit=limit,
            skip=skip,
            include_inactive=include_inactive
        )

        cursor = self._execute_query(sql, params)

        columns = [column[0] for column in cursor.description]

        return [
            dict(zip(columns, row))
            for row in cursor.fetchall()
        ]

    # Devuelve cada fila como diccionario {columna: valor} para que lo consuma InventoryData.
    def _find_events(
        self,
        filter: Filter | None = None,
        projection: Projection | None = None,
        sort: Sort | None = None,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[dict]:
        compiler = _QueryCompiler()

        # Compilamos la consulta SQL parametrizada para la entidad "events"
        sql, params = compiler._compile_query(
            entity="events",
            filter=filter,
            projection=projection,
            sort=sort,
            limit=limit,
            skip=skip,
        )

        # Ejecutamos la consulta en SQLite
        cursor = self._execute_query(sql, params)

        # Obtenemos los nombres de las columnas que devolvió la consulta (primer elemento de la tupla description)
        columns = [column[0] for column in cursor.description]

        # Convertimos cada fila de SQLite en un diccionario {columna: valor}
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    # Cuenta cuántos productos cumplen el filtro sin traer todas las filas a memoria.
    def _count_products(self, filter: Filter | None = None, include_inactive: bool = False) -> int:
        compiler = _QueryCompiler()

        sql, params = compiler._compile_query(
        entity="products",
        filter=filter,
        projection=Projection({"id": 1}),
        include_inactive=include_inactive
        )   

        count_sql = f"SELECT COUNT(*) FROM ({sql})"

        cursor = self._execute_query(count_sql, params)

        return cursor.fetchone()[0]

    # Cuenta cuántos eventos cumplen el filtro sin traer todas las filas a memoria.
    def _count_events(self, filter: Filter | None = None) -> int:
        compiler = _QueryCompiler()

        sql, params = compiler._compile_query(
        entity="events",
        filter=filter,
        projection=Projection({"id": 1})
        )

        count_sql = f"SELECT COUNT(*) FROM ({sql})"

        cursor = self._execute_query(count_sql, params)

        return cursor.fetchone()[0]

    # T04: Actualiza los campos principales y los atributos de un producto.
    def _update_product(self, product_id: str, changes: dict) -> int:
        allowed_fields = ("name", "category", "description")

        fields_to_update = {
            field: changes[field]
            for field in allowed_fields
            if field in changes
        }

        updated = 0

        if fields_to_update:
            assignments = ", ".join(
                f"{field} = ?" for field in fields_to_update
            )

            values = list(fields_to_update.values())
            values.append(product_id)

            cursor = self.conn.execute(
                f"""
                UPDATE products
                SET {assignments}
                WHERE id = ? AND active = 1
                """,
                values
            )

            updated = cursor.rowcount

        if "$set" in changes or "$unset" in changes:
            attributes_updated = self._update_attributes(
                product_id,
                changes
            )

            updated = max(updated, attributes_updated)

        return updated

    # T04: Aplica $set y $unset sobre los atributos JSON del producto.
    def _update_attributes(self, product_id: str, changes: dict) -> int:
        cursor = self.conn.execute(
            """
            SELECT attributes
            FROM products
            WHERE id = ? AND active = 1
            """,
            (product_id,)
        )

        row = cursor.fetchone()

        if row is None:
            return 0

        attributes = json.loads(row[0])

        for key, value in changes.get("$set", {}).items():
            attributes[key] = value

        for key in changes.get("$unset", {}):
            attributes.pop(key, None)

        attributes_json = json.dumps(
            attributes,
            ensure_ascii=False
        )

        cursor = self.conn.execute(
            """
            UPDATE products
            SET attributes = ?
            WHERE id = ? AND active = 1
            """,
            (attributes_json, product_id)
        )

        return cursor.rowcount

    # Devuelve el stock de un producto en un momento específico.
    def _get_stock_at(self, product_id: str, timestamp: str) -> int:
        pass

    # Devuelve el historial de stock de un producto entre dos fechas.
    def _get_stock_history(self, product_id: str, start: str, end: str) -> list[dict]:
        pass

    # Ejecuta una consulta SQL con parámetros y devuelve el cursor.
    def _execute_query(self, sql: str, parameters: list) -> sqlite3.Cursor:
        return self.conn.execute(sql, parameters)

    # Migración de esquema: asegura que bases SQLite previas tengan la columna attributes en events.
    def _migrate_schema(self) -> None:
        columns = {
            row[1] for row in self.conn.execute("PRAGMA table_info(events)").fetchall()
        }
        if "attributes" not in columns:
            self.conn.execute(
                "ALTER TABLE events ADD COLUMN attributes TEXT NOT NULL DEFAULT '{}'"
            )
