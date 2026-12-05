from __future__ import annotations

import json
import math
import pandas as pd
import requests

from .exceptions import (
    InsufficientDataError,
    InvalidFilterError,
    InvalidProjectionError,
    ProductNotFoundError,
)
from .inventory import Inventory
from .models import EventType
from .query import Filter, Projection, _QueryCompiler

_VALID_KINDS = ("products", "events", "sales")

_MOVEMENT_EVENT_TYPES = {
    EventType.STOCK_RECEIVED,
    EventType.STOCK_REMOVED,
    EventType.STOCK_ADJUSTED_IN,
    EventType.STOCK_ADJUSTED_OUT,
}

_LIFECYCLE_EVENT_TYPES = {
    EventType.PRODUCT_CREATED,
    EventType.PRODUCT_DELETED,
}

_VALID_EVENT_TYPES = _MOVEMENT_EVENT_TYPES | _LIFECYCLE_EVENT_TYPES

_EVENT_TYPE_ALIASES = {
    # Entradas de stock
    "stock_received": EventType.STOCK_RECEIVED,
    "received": EventType.STOCK_RECEIVED,
    "receive": EventType.STOCK_RECEIVED,
    "in": EventType.STOCK_RECEIVED,
    "entrada": EventType.STOCK_RECEIVED,
    "ingreso": EventType.STOCK_RECEIVED,
    "compra": EventType.STOCK_RECEIVED,
    "purchase": EventType.STOCK_RECEIVED,
    "restock": EventType.STOCK_RECEIVED,
    "stock_in": EventType.STOCK_RECEIVED,
    # Salidas de stock
    "stock_removed": EventType.STOCK_REMOVED,
    "removed": EventType.STOCK_REMOVED,
    "remove": EventType.STOCK_REMOVED,
    "out": EventType.STOCK_REMOVED,
    "salida": EventType.STOCK_REMOVED,
    "egreso": EventType.STOCK_REMOVED,
    "venta": EventType.STOCK_REMOVED,
    "sale": EventType.STOCK_REMOVED,
    "sales": EventType.STOCK_REMOVED,
    "loss": EventType.STOCK_REMOVED,
    "perdida": EventType.STOCK_REMOVED,
    "pérdida": EventType.STOCK_REMOVED,
    "merma": EventType.STOCK_REMOVED,
    "stock_out": EventType.STOCK_REMOVED,
    # Ajustes positivos
    "stock_adjusted_in": EventType.STOCK_ADJUSTED_IN,
    "adjusted_in": EventType.STOCK_ADJUSTED_IN,
    "adjust_in": EventType.STOCK_ADJUSTED_IN,
    "ajuste_in": EventType.STOCK_ADJUSTED_IN,
    "ajuste_positivo": EventType.STOCK_ADJUSTED_IN,
    "ajuste_+": EventType.STOCK_ADJUSTED_IN,
    "ajuste+": EventType.STOCK_ADJUSTED_IN,
    "adjustment_in": EventType.STOCK_ADJUSTED_IN,
    # Ajustes negativos
    "stock_adjusted_out": EventType.STOCK_ADJUSTED_OUT,
    "adjusted_out": EventType.STOCK_ADJUSTED_OUT,
    "adjust_out": EventType.STOCK_ADJUSTED_OUT,
    "ajuste_out": EventType.STOCK_ADJUSTED_OUT,
    "ajuste_negativo": EventType.STOCK_ADJUSTED_OUT,
    "ajuste_-": EventType.STOCK_ADJUSTED_OUT,
    "ajuste-": EventType.STOCK_ADJUSTED_OUT,
    "adjustment_out": EventType.STOCK_ADJUSTED_OUT,
    # Ciclo de vida
    "product_created": EventType.PRODUCT_CREATED,
    "created": EventType.PRODUCT_CREATED,
    "alta": EventType.PRODUCT_CREATED,
    "product_deleted": EventType.PRODUCT_DELETED,
    "deleted": EventType.PRODUCT_DELETED,
    "baja": EventType.PRODUCT_DELETED,
}

_GENERIC_ADJUSTMENT_ALIASES = {
    "adjustment",
    "ajuste",
    "stock_adjusted",
    "adjust",
}

_INFERRED_REASON_FROM_TYPE = {
    "venta": "sale",
    "sale": "sale",
    "sales": "sale",
    "compra": "purchase",
    "purchase": "purchase",
    "restock": "purchase",
    "loss": "loss",
    "perdida": "loss",
    "pérdida": "loss",
    "merma": "loss",
}

_REASON_ALIASES = {
    "venta": "sale",
    "sale": "sale",
    "sales": "sale",
    "compra": "purchase",
    "purchase": "purchase",
    "perdida": "loss",
    "pérdida": "loss",
    "loss": "loss",
    "merma": "loss",
    "devolucion": "return",
    "devolución": "return",
    "return": "return",
    "otro": "other",
    "other": "other",
}

_REQUIRED_COLUMNS = {
    "products": ("id", "name"),
    "events": ("product_id", "type", "quantity", "timestamp"),
    "sales": ("product_id", "quantity", "timestamp"),
}

_MISSING = object()


class InventoryData:
    def __init__(self) -> None:
        self._inventory = None
        self._df = None
        self._source = None
        self._path = None
        self._url = None
        self._mapping = None
        self._kind = None
        self._records_path = None
        self._sources = None
        self._complete_history = False

    @classmethod
    def from_sources(cls, products: InventoryData, events: InventoryData, *,
                     complete_history: bool = False) -> InventoryData:
        """Combina dos fuentes externas. complete_history declara un historial desde saldo cero."""
        if not isinstance(products, cls) or products._kind != "products":
            raise ValueError("Se requiere una fuente externa de productos")
        if not isinstance(events, cls) or events._kind not in ("events", "sales"):
            raise ValueError("Se requiere una fuente externa de eventos o ventas")
        if type(complete_history) is not bool or (complete_history and events._kind != "events"):
            raise ValueError("Solo un historial completo de eventos permite reconstruir stock")
        instance = cls()
        instance._sources = (products, events)
        instance._source = "combined"
        instance._complete_history = complete_history
        return instance

    @classmethod
    def from_inventory(cls, inventory: Inventory) -> InventoryData:
        if not isinstance(inventory, Inventory):
            raise TypeError("Se esperaba una instancia de Inventory")

        instance = cls()
        instance._inventory = inventory
        instance._source = "inventory"

        return instance

    @classmethod
    def from_csv(cls, path: str, mapping: dict, kind: str) -> InventoryData:
        if kind not in _VALID_KINDS:
            raise ValueError("Invalid kind")
        if not isinstance(mapping, dict):
            raise TypeError("El mapeo debe ser un diccionario")
        df = cls._load_csv(path)
        df = cls._rename_columns(df, mapping)
        instance = cls()
        instance._df = df
        instance._source = "csv"
        instance._path = path
        instance._mapping = dict(mapping)
        instance._kind = kind
        instance.clean()

        return instance

    @classmethod
    def from_api(
        cls,
        url: str,
        mapping: dict,
        kind: str,
        *,
        records_path: str | None = None
    ) -> InventoryData:
        if kind not in _VALID_KINDS:
            raise ValueError("Invalid kind")
        if not isinstance(mapping, dict):
            raise TypeError("El mapeo debe ser un diccionario")
        data = cls._fetch_api(url)
        records = cls._extract_json_records(data, records_path)
        df = pd.DataFrame.from_records(records)
        df = cls._rename_columns(df, mapping)
        instance = cls()
        instance._df = df
        instance._source = "api"
        instance._url = url
        instance._mapping = dict(mapping)
        instance._kind = kind
        instance._records_path = records_path
        instance.clean()

        return instance

    @classmethod
    def from_dataframe(
        cls,
        df: pd.DataFrame,
        mapping: dict,
        kind: str
    ) -> InventoryData:
        if kind not in _VALID_KINDS:
            raise ValueError("Invalid kind")
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Expected a DataFrame")
        if not isinstance(mapping, dict):
            raise TypeError("El mapeo debe ser un diccionario")
        renamed = cls._rename_columns(df.copy(), mapping)
        instance = cls()
        instance._df = renamed
        instance._source = "dataframe"
        instance._mapping = dict(mapping)
        instance._kind = kind
        instance.clean()

        return instance

    def get_products(
        self,
        filter: Filter | None = None,
        projection: Projection | None = None
    ) -> pd.DataFrame:
        if self._sources is not None:
            return self._sources[0].get_products(filter, projection)
        if self._inventory is not None:
            products = self._query_inventory_products(filter, projection)
            if projection is not None and projection.to_dict():
                return self._projected_rows(products, projection, _QueryCompiler._PRODUCT_FIELDS)
            return self._products_to_dataframe(products)

        if self._df is not None:
            if self._kind != "products":
                return pd.DataFrame()
            df = self._df.copy()
            df = self._filter_dataframe(df, filter)
            df = self._project_dataframe(df, projection)
            return df.reset_index(drop=True)

        raise RuntimeError("No hay una fuente de datos conectada")

    def get_events(
        self,
        filter: Filter | None = None,
        projection: Projection | None = None
    ) -> pd.DataFrame:
        if self._sources is not None:
            return self._sources[1].get_events(filter, projection)
        if self._inventory is not None:
            events = self._query_inventory_events(filter, projection)
            if projection is not None and projection.to_dict():
                return self._projected_rows(events, projection, _QueryCompiler._EVENT_FIELDS)
            return self._events_to_dataframe(events)

        if self._df is not None:
            if self._kind not in ("events", "sales"):
                return pd.DataFrame()
            df = self._df.copy()
            df = self._filter_dataframe(df, filter)
            df = self._project_dataframe(df, projection)
            return df.reset_index(drop=True)

        raise RuntimeError("No hay una fuente de datos conectada")

    @staticmethod
    def _projected_rows(rows, projection, available):
        fields = projection.to_dict()
        columns = list(fields) if 1 in fields.values() else [field for field in available if field not in fields]
        df = pd.DataFrame.from_records(rows, columns=columns)
        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"].map(lambda value: pd.to_datetime(value, utc=True)), utc=True)
        return df

    def _has_event_source(self):
        return (self._inventory is not None or self._sources is not None
                or self._kind in ("events", "sales"))

    def _history_inputs(self):
        if self._inventory is not None:
            products = self._products_to_dataframe(self._inventory.find(include_inactive=True))
            return products, self.get_events()
        kind = self._sources[1]._kind if self._sources is not None else self._kind
        if kind != "events":
            raise InsufficientDataError("Se requiere un historial completo de movimientos")
        products, events = self.get_products(), self.get_events()
        self._validate_schema(events, "events")
        if self._sources is not None:
            self._validate_references(products, events)
        ids = set(events["product_id"].astype(str))
        if "id" in products.columns:
            ids.update(products["id"].astype(str))
        created = set(events.loc[events["type"] == EventType.PRODUCT_CREATED, "product_id"].astype(str))
        if not self._complete_history and not ids.issubset(created):
            raise InsufficientDataError("No se conoce el saldo inicial de todos los productos")
        return products, events

    def get_stock_at(
        self,
        timestamp: str,
        filter: Filter | None = None
    ) -> pd.DataFrame:
        cutoff = pd.to_datetime(timestamp, utc=True)
        if not isinstance(cutoff, pd.Timestamp) or pd.isna(cutoff):
            raise ValueError("Timestamp inválido")
        products, events = self._history_inputs()
        ids = set(products["id"].astype(str)) if "id" in products.columns else set()
        balances = pd.Series(dtype="int64")
        if not events.empty:
            ids.update(events["product_id"].astype(str))
            signs = {EventType.STOCK_RECEIVED: 1, EventType.STOCK_ADJUSTED_IN: 1,
                     EventType.STOCK_REMOVED: -1, EventType.STOCK_ADJUSTED_OUT: -1}
            selected = events.loc[pd.to_datetime(events["timestamp"], utc=True) <= cutoff]
            quantities = selected["quantity"] * selected["type"].map(signs).fillna(0)
            balances = quantities.groupby(selected["product_id"].astype(str)).sum()
        result = pd.DataFrame({"id": pd.Series(sorted(ids), dtype="string")})
        if "id" in products.columns:
            catalog = products.drop(columns=["stock"], errors="ignore").copy()
            catalog["id"] = catalog["id"].astype("string")
            result = result.merge(catalog, on="id", how="left")
        result["stock"] = result["id"].map(balances).fillna(0).astype("int64")
        if (result["stock"] < 0).any():
            raise InsufficientDataError("El historial contiene un saldo negativo")
        return self._filter_dataframe(result, filter).reset_index(drop=True)

    def clean(self) -> None:
        if self._sources is not None:
            for source in self._sources:
                source.clean()
            return
        if self._inventory is not None and self._df is None:
            return

        if self._df is None or self._kind is None:
            raise InsufficientDataError(
                "No hay una fuente de datos cargada para limpiar."
            )

        df = self._df.copy()
        df = self._normalize_types(df, self._kind)
        if self._kind in ("events", "sales") or "timestamp" in df.columns:
            df = self._normalize_dates(df)
        if self._kind in ("events", "sales"):
            df = self._normalize_event_types(df)
        df = self._handle_missing_values(df, self._kind)
        df = self._handle_duplicates(df, self._kind)

        # Garantiza columna 'id' en eventos/ventas externos para compatibilidad con InventoryStatistics
        if self._kind in ("events", "sales") and "id" not in df.columns:
            df.insert(0, "id", pd.Series(range(1, len(df) + 1), dtype="int64"))

        self._df = df.reset_index(drop=True)

    def validate(self) -> dict:
        errors: list[str] = []
        warnings: list[str] = []

        if self._sources is not None:
            reports = [source.validate() for source in self._sources]
            errors = [error for report in reports for error in report["errors"]]
            warnings = [warning for report in reports for warning in report["warnings"]]
            try:
                self._validate_references(self.get_products(), self.get_events())
            except (InsufficientDataError, ValueError) as exc:
                errors.append(str(exc))
            return {"valid": not errors, "errors": errors, "warnings": warnings,
                    "row_count": sum(report["row_count"] for report in reports)}

        if self._inventory is not None:
            try:
                raw_products = self._inventory.find(include_inactive=True)
                products_df = self._products_to_dataframe(raw_products)
            except Exception as exc:
                errors.append(f"No se pudieron obtener los productos: {exc}")
                products_df = pd.DataFrame()

            try:
                events_df = self.get_events()
            except Exception as exc:
                errors.append(f"No se pudieron obtener los eventos: {exc}")
                events_df = pd.DataFrame()

            if products_df.empty:
                warnings.append("No hay productos registrados en el inventario.")
            else:
                try:
                    self._validate_schema(products_df, "products")
                except (InsufficientDataError, ValueError) as exc:
                    errors.append(str(exc))

            if events_df.empty:
                warnings.append("No hay eventos registrados en el inventario.")
            else:
                try:
                    self._validate_schema(events_df, "events")
                except (InsufficientDataError, ValueError) as exc:
                    errors.append(str(exc))

            if not events_df.empty:
                ref_products_df = products_df
                if "product_id" in events_df.columns:
                    known_ids = (
                        set(products_df["id"].dropna().astype(str))
                        if "id" in products_df.columns
                        else set()
                    )
                    missing_ids = (
                        set(events_df["product_id"].dropna().astype(str)) - known_ids
                    )
                    inactive_rows = []
                    for pid in sorted(missing_ids):
                        try:
                            self._inventory.history(pid)
                        except ProductNotFoundError:
                            continue
                        inactive_rows.append({"id": pid})
                    if inactive_rows:
                        extra_df = pd.DataFrame(inactive_rows)
                        if ref_products_df.empty:
                            ref_products_df = extra_df
                        else:
                            ref_products_df = pd.concat(
                                [ref_products_df[["id"]], extra_df],
                                ignore_index=True,
                            )
                try:
                    self._validate_references(ref_products_df, events_df)
                except (InsufficientDataError, ValueError) as exc:
                    errors.append(str(exc))

            self._collect_optional_warnings(products_df, "products", warnings)
            self._collect_optional_warnings(events_df, "events", warnings)

            return {
                "valid": len(errors) == 0,
                "errors": errors,
                "warnings": warnings,
                "row_count": len(products_df) + len(events_df),
            }

        if self._df is not None and self._kind is not None:
            row_count = len(self._df)
            try:
                self._validate_schema(self._df, self._kind)
            except (InsufficientDataError, ValueError) as exc:
                errors.append(str(exc))

            if self._df.empty:
                warnings.append("La fuente de datos no contiene registros.")
            else:
                self._collect_optional_warnings(self._df, self._kind, warnings)

            return {
                "valid": len(errors) == 0,
                "errors": errors,
                "warnings": warnings,
                "row_count": row_count,
            }

        errors.append("No hay una fuente de datos conectada.")
        return {
            "valid": False,
            "errors": errors,
            "warnings": warnings,
            "row_count": 0,
        }

    def refresh(self) -> None:
        if self._sources is not None:
            for source in self._sources:
                source.refresh()
        elif self._source == "csv":
            df = self._load_csv(self._path)
            df = self._rename_columns(df, self._mapping)
            self._df = df
            self.clean()
        elif self._source == "api":
            data = self._fetch_api(self._url)
            records = self._extract_json_records(data, self._records_path)
            df = pd.DataFrame.from_records(records)
            self._df = self._rename_columns(df, self._mapping)
            self.clean()

    @staticmethod
    def _load_csv(path: str) -> pd.DataFrame:
        df = pd.read_csv(path, dtype=str)
        return df

    @staticmethod
    def _fetch_api(url: str) -> dict | list:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        py = response.json()
        if isinstance(py, (dict, list)):
            return py
        raise ValueError("Invalid JSON structure")

    @staticmethod
    def _extract_json_records(
        data: dict | list,
        records_path: str | None = None
    ) -> list[dict]:
        py = data
        if records_path is not None:
            keys = records_path.split(".")
            for key in keys:
                if not isinstance(py, dict) or key not in py:
                    raise ValueError("Invalid records path")
                py = py[key]

        if isinstance(py, list) and all(isinstance(item, dict) for item in py):
            return py
        raise ValueError("Invalid JSON structure")

    def _query_inventory_products(
        self,
        filter: Filter | None,
        projection: Projection | None
    ) -> list[dict]:
        if self._inventory is None:
            raise RuntimeError(
                "No hay una instancia de Inventory conectada"
            )

        products = self._inventory.find(
            filter=filter,
            projection=projection
        )

        if products is None:
            raise RuntimeError("No se pudieron obtener los productos")

        return products

    def _query_inventory_events(
        self,
        filter: Filter | None,
        projection: Projection | None
    ) -> list[dict]:
        if self._inventory is None:
            raise RuntimeError(
                "No hay una instancia de Inventory conectada"
            )

        events = self._inventory.find_events(
            filter=filter,
            projection=projection
        )

        if events is None:
            raise RuntimeError("No se pudieron obtener los eventos")

        return events

    def _products_to_dataframe(self, products: list) -> pd.DataFrame:
        if not isinstance(products, list):
            raise TypeError("Los productos deben estar en una lista")

        if not products:
            return pd.DataFrame(columns=[*_QueryCompiler._PRODUCT_FIELDS, "unit_cost", "lead_time_days", "minimum_stock"])

        df = pd.DataFrame.from_records(products)

        # Statistics necesita unit_cost, lead_time_days y minimum_stock como columnas.
        # En inventory residen dentro de attributes.
        for name in ("unit_cost", "lead_time_days", "minimum_stock"):
            if name in df.columns:
                continue
            values = []
            for record in products:
                attributes = self._parse_attributes(record.get("attributes"))
                values.append(attributes.get(name))
            df[name] = values

        # Precios, costos y plazos deben ser numéricos
        for name in ("unit_cost", "lead_time_days", "minimum_stock"):
            df[name] = pd.to_numeric(df[name], errors="coerce")

        return df

    def _events_to_dataframe(self, events: list) -> pd.DataFrame:
        if not isinstance(events, list):
            raise TypeError("Los eventos deben estar en una lista")

        if not events:
            return pd.DataFrame(columns=[*_QueryCompiler._EVENT_FIELDS, "reason", "unit_price", "unit_cost"])

        df = pd.DataFrame.from_records(events)

        # Statistics necesita reason, unit_price y unit_cost como columnas.
        # En inventory son atributos del evento.
        for name in ("reason", "unit_price", "unit_cost"):
            if name in df.columns:
                continue
            values = []
            for record in events:
                attributes = self._parse_attributes(record.get("attributes"))
                values.append(attributes.get(name))
            df[name] = values

        # Ya que precios y costos son números, si no tengo alguno lo dejo en NaN
        for name in ("unit_price", "unit_cost"):
            df[name] = pd.to_numeric(df[name], errors="coerce")

        # El formato común pide la fecha como datetime (en sqlite es texto)
        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"].map(lambda value: pd.to_datetime(value, utc=True)), utc=True)

        return df

    @staticmethod
    def _rename_columns(
        df: pd.DataFrame,
        mapping: dict
    ) -> pd.DataFrame:
        return df.rename(columns=mapping)

    def _normalize_types(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> pd.DataFrame:
        if kind not in _VALID_KINDS:
            raise ValueError(f"Tipo de datos inválido: {kind!r}")
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")

        result = df.copy()
        if result.empty:
            return result

        if kind == "products":
            for col in ("id", "name", "category", "description"):
                if col in result.columns:
                    result[col] = self._clean_text_series(result[col])

            for col in ("stock", "minimum_stock", "lead_time_days"):
                if col in result.columns:
                    result[col] = self._to_numeric_series(result[col], integer=True)

            if "unit_cost" in result.columns:
                result["unit_cost"] = self._to_numeric_series(result["unit_cost"], integer=False)

            if "active" in result.columns:
                result["active"] = self._to_bool_series(result["active"])
        else:
            for col in ("product_id", "type"):
                if col in result.columns:
                    result[col] = self._clean_text_series(result[col])

            if "reason" in result.columns:
                cleaned_reason = self._clean_text_series(result["reason"])
                result["reason"] = cleaned_reason.map(
                    lambda v: _REASON_ALIASES.get(v.lower(), v.lower())
                    if pd.notna(v)
                    else pd.NA
                ).astype("string")

            if "id" in result.columns:
                result["id"] = self._normalize_event_id_series(result["id"])

            if "quantity" in result.columns:
                result["quantity"] = self._to_numeric_series(result["quantity"], integer=True)

            for col in ("unit_price", "unit_cost"):
                if col in result.columns:
                    result[col] = self._to_numeric_series(result[col], integer=False)

        return result

    def _normalize_dates(self, df: pd.DataFrame) -> pd.DataFrame:
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")

        result = df.copy()
        if result.empty:
            return result

        for col in ("timestamp", "date"):
            if col not in result.columns:
                continue
            series = result[col]
            if not pd.api.types.is_datetime64_any_dtype(series):
                series = series.map(
                    lambda v: (
                        None
                        if v is None
                        or (not isinstance(v, (dict, list, tuple)) and pd.isna(v))
                        or (isinstance(v, str) and not v.strip())
                        else (v.strip() if isinstance(v, str) else v)
                    )
                )
            result[col] = pd.to_datetime(series, utc=True, errors="coerce", format="mixed")

        return result

    def _normalize_event_types(self, df: pd.DataFrame) -> pd.DataFrame:
        # Los tipos quedan con los valores de EventType
        # (STOCK_RECEIVED, STOCK_REMOVED, STOCK_ADJUSTED_IN, STOCK_ADJUSTED_OUT);
        # la dirección la da el tipo y quantity es positiva.
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")

        result = df.copy()
        is_sales_kind = self._kind == "sales"

        if result.empty:
            if is_sales_kind:
                if "type" not in result.columns:
                    result["type"] = pd.Series(dtype="string")
                if "reason" not in result.columns:
                    result["reason"] = pd.Series(dtype="string")
            return result

        has_quantity = "quantity" in result.columns
        quantities = (
            self._to_numeric_series(result["quantity"], integer=False)
            if has_quantity
            else pd.Series([math.nan] * len(result), index=result.index, dtype="float64")
        )

        has_type = "type" in result.columns
        raw_types = (
            self._clean_text_series(result["type"])
            if has_type
            else pd.Series([pd.NA] * len(result), index=result.index, dtype="string")
        )

        has_reason = "reason" in result.columns
        raw_reasons = (
            self._clean_text_series(result["reason"])
            if has_reason
            else pd.Series([pd.NA] * len(result), index=result.index, dtype="string")
        )

        normalized_types: list = []
        normalized_reasons: list = []
        normalized_quantities: list = []
        reason_inferred = False

        for idx in result.index:
            raw_type = raw_types.at[idx]
            qty = quantities.at[idx]
            qty_valid = pd.notna(qty)
            reason_val = raw_reasons.at[idx]

            if pd.isna(raw_type):
                if is_sales_kind:
                    mapped_type = EventType.STOCK_REMOVED
                    if pd.isna(reason_val):
                        reason_val = "sale"
                        reason_inferred = True
                elif qty_valid and qty < 0:
                    mapped_type = EventType.STOCK_REMOVED
                elif qty_valid and qty > 0:
                    mapped_type = EventType.STOCK_RECEIVED
                else:
                    mapped_type = pd.NA
            else:
                key = str(raw_type).strip().lower().replace("-", "_").replace(" ", "_")
                if key in _GENERIC_ADJUSTMENT_ALIASES:
                    if qty_valid and qty < 0:
                        mapped_type = EventType.STOCK_ADJUSTED_OUT
                    else:
                        mapped_type = EventType.STOCK_ADJUSTED_IN
                elif key in _EVENT_TYPE_ALIASES:
                    mapped_type = _EVENT_TYPE_ALIASES[key]
                    if key in _INFERRED_REASON_FROM_TYPE and pd.isna(reason_val):
                        reason_val = _INFERRED_REASON_FROM_TYPE[key]
                        reason_inferred = True
                else:
                    mapped_type = str(raw_type).strip()

                # Si la cantidad viene negativa en tipos positivos, invertimos la dirección
                if qty_valid and qty < 0:
                    if mapped_type == EventType.STOCK_RECEIVED:
                        mapped_type = EventType.STOCK_REMOVED
                    elif mapped_type == EventType.STOCK_ADJUSTED_IN:
                        mapped_type = EventType.STOCK_ADJUSTED_OUT

            if is_sales_kind and pd.isna(reason_val):
                reason_val = "sale"
                reason_inferred = True

            if qty_valid and mapped_type in _MOVEMENT_EVENT_TYPES:
                normalized_quantities.append(abs(qty))
            else:
                normalized_quantities.append(qty)

            normalized_types.append(mapped_type)
            normalized_reasons.append(reason_val)

        result["type"] = pd.Series(normalized_types, index=result.index, dtype="string")

        if has_reason or is_sales_kind or reason_inferred:
            result["reason"] = pd.Series(normalized_reasons, index=result.index, dtype="string")

        if has_quantity:
            qty_series = pd.Series(normalized_quantities, index=result.index, dtype="float64")
            result["quantity"] = self._to_numeric_series(qty_series, integer=True)

        return result

    def _handle_missing_values(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> pd.DataFrame:
        if kind not in _VALID_KINDS:
            raise ValueError(f"Tipo de datos inválido: {kind!r}")
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")

        result = df.copy()
        if result.empty:
            return result

        if kind == "products":
            critical = [col for col in ("id",) if col in result.columns]
            if critical:
                result = result.dropna(subset=critical)
            if "active" in result.columns:
                result["active"] = result["active"].fillna(True).astype(bool)
        elif kind == "events":
            critical = [
                col for col in ("product_id", "type", "quantity", "timestamp")
                if col in result.columns
            ]
            if critical:
                result = result.dropna(subset=critical)
        elif kind == "sales":
            critical = [
                col for col in ("product_id", "quantity", "timestamp")
                if col in result.columns
            ]
            if critical:
                result = result.dropna(subset=critical)
            if "type" in result.columns:
                result["type"] = result["type"].fillna(EventType.STOCK_REMOVED).astype("string")
            if "reason" in result.columns:
                result["reason"] = result["reason"].fillna("sale").astype("string")

        # Re-tipifica columnas enteras si tras eliminar nulos todos los valores son enteros
        for col in ("stock", "quantity", "minimum_stock", "lead_time_days"):
            if col in result.columns and not result.empty:
                result[col] = self._to_numeric_series(result[col], integer=True)

        return result.reset_index(drop=True)

    def _handle_duplicates(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> pd.DataFrame:
        if kind not in _VALID_KINDS:
            raise ValueError(f"Tipo de datos inválido: {kind!r}")
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")

        result = df.copy()
        if result.empty:
            return result

        if "id" in result.columns:
            result = result.drop_duplicates(subset=["id"], keep="first")
        else:
            hashable_cols = [
                col
                for col in result.columns
                if not result[col].map(lambda v: isinstance(v, (dict, list, set))).any()
            ]
            if hashable_cols:
                result = result.drop_duplicates(subset=hashable_cols, keep="first")

        return result.reset_index(drop=True)

    def _validate_schema(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> None:
        if kind not in _VALID_KINDS:
            raise ValueError(f"Tipo de datos inválido: {kind!r}")
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")

        required = _REQUIRED_COLUMNS[kind]
        missing_cols = [col for col in required if col not in df.columns]
        if missing_cols:
            raise InsufficientDataError(
                f"Faltan columnas requeridas para {kind!r}: {missing_cols}"
            )

        if df.empty:
            return

        # Verifica nulos en columnas requeridas
        for col in required:
            if df[col].isna().any():
                raise ValueError(
                    f"La columna requerida {col!r} contiene valores nulos."
                )

        if kind == "products":
            if df["id"].astype(str).duplicated().any():
                raise ValueError("Existen productos con 'id' duplicado.")

            for col in ("stock", "unit_cost", "minimum_stock", "lead_time_days"):
                if col not in df.columns:
                    continue
                non_null = df[col].dropna()
                if non_null.empty:
                    continue
                if not pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col]):
                    raise ValueError(f"La columna {col!r} debe ser numérica.")
                if (non_null < 0).any():
                    raise ValueError(
                        f"La columna {col!r} no puede contener valores negativos."
                    )
        else:
            if not pd.api.types.is_datetime64_any_dtype(df["timestamp"]):
                raise ValueError(
                    "La columna 'timestamp' debe tener formato datetime."
                )

            if not pd.api.types.is_numeric_dtype(df["quantity"]) or pd.api.types.is_bool_dtype(df["quantity"]):
                raise ValueError("La columna 'quantity' debe ser numérica.")

            if "id" in df.columns:
                ids = df["id"].dropna()
                if ids.astype(str).duplicated().any():
                    raise ValueError("Existen eventos con 'id' duplicado.")

            if "type" in df.columns:
                invalid_types = sorted(
                    {
                        str(t)
                        for t in df["type"].dropna().unique()
                        if str(t) not in _VALID_EVENT_TYPES
                    }
                )
                if invalid_types:
                    raise ValueError(
                        f"Tipos de evento inválidos: {invalid_types}"
                    )

                movement_mask = df["type"].isin(_MOVEMENT_EVENT_TYPES)
                if (df.loc[movement_mask, "quantity"] <= 0).any():
                    raise ValueError(
                        "Los eventos de movimiento deben tener 'quantity' mayor a 0."
                    )

                lifecycle_mask = df["type"].isin(_LIFECYCLE_EVENT_TYPES)
                if (df.loc[lifecycle_mask, "quantity"] != 0).any():
                    raise ValueError(
                        "Los eventos de ciclo de vida deben tener 'quantity' igual a 0."
                    )
            else:
                if (df["quantity"] <= 0).any():
                    raise ValueError(
                        "Los registros de ventas deben tener 'quantity' mayor a 0."
                    )

            for col in ("unit_price", "unit_cost"):
                if col not in df.columns:
                    continue
                non_null = df[col].dropna()
                if non_null.empty:
                    continue
                if not pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col]):
                    raise ValueError(f"La columna {col!r} debe ser numérica.")
                if (non_null < 0).any():
                    raise ValueError(
                        f"La columna {col!r} no puede contener valores negativos."
                    )

    def _validate_references(
        self,
        products: pd.DataFrame,
        events: pd.DataFrame
    ) -> None:
        if not isinstance(products, pd.DataFrame) or not isinstance(events, pd.DataFrame):
            raise TypeError("Se esperaban DataFrames para productos y eventos")

        if events.empty:
            return

        if "product_id" not in events.columns:
            raise InsufficientDataError(
                "Los eventos no contienen la columna 'product_id'."
            )

        if events["product_id"].isna().any():
            raise ValueError("Existen eventos con 'product_id' nulo.")

        if products.empty:
            raise ValueError(
                "Existen eventos que referencian productos inexistentes (catálogo vacío)."
            )

        if "id" not in products.columns:
            raise InsufficientDataError(
                "Los productos no contienen la columna 'id'."
            )

        product_ids = set(products["id"].dropna().astype(str))
        event_product_ids = set(events["product_id"].dropna().astype(str))
        missing = sorted(event_product_ids - product_ids)
        if missing:
            raise ValueError(
                f"Referencias inválidas: los siguientes product_id no existen en productos: {missing}"
            )

    def _filter_dataframe(
        self,
        df: pd.DataFrame,
        filter: Filter | None
    ) -> pd.DataFrame:
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")
        if filter is None:
            return df.copy()
        if not isinstance(filter, Filter):
            raise InvalidFilterError("Se esperaba una instancia de Filter")

        conditions = filter.to_dict()
        if not conditions or df.empty:
            return df.copy()

        mask = self._eval_filter_mask(df, conditions)
        return df.loc[mask].copy()

    def _project_dataframe(
        self,
        df: pd.DataFrame,
        projection: Projection | None
    ) -> pd.DataFrame:
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Se esperaba un DataFrame")
        if projection is None:
            return df.copy()
        if not isinstance(projection, Projection):
            raise InvalidProjectionError("Se esperaba una instancia de Projection")

        fields = projection.to_dict()
        if not fields:
            return df.copy()

        is_inclusion = 1 in fields.values()

        if is_inclusion:
            projected_data: dict[str, pd.Series] = {}
            missing_cols: list[str] = []
            for field in fields:
                if field in df.columns:
                    projected_data[field] = df[field]
                elif field.startswith("attributes."):
                    extracted = self._extract_attribute_series(df, field)
                    if extracted is None:
                        missing_cols.append(field)
                    else:
                        projected_data[field] = extracted[0]
                else:
                    missing_cols.append(field)

            if missing_cols:
                raise InvalidProjectionError(
                    f"Columnas inexistentes en la proyección: {missing_cols}"
                )

            return pd.DataFrame(projected_data, index=df.index)

        # Modo exclusión (todos los valores son 0)
        if df.empty and len(df.columns) == 0:
            return df.copy()

        unknown = [field for field in fields if field not in df.columns]
        if unknown:
            raise InvalidProjectionError(
                f"Columnas inexistentes en la proyección: {unknown}"
            )

        remaining = [col for col in df.columns if col not in fields]
        if not remaining:
            raise InvalidProjectionError(
                "La proyección no devuelve ningún campo"
            )

        return df[remaining].copy()

    # ----- Funciones auxiliares internas -----

    def _eval_filter_mask(self, df: pd.DataFrame, conditions: dict) -> pd.Series:
        mask = pd.Series(True, index=df.index, dtype=bool)

        for key, value in conditions.items():
            if key == "$and":
                for subfilter in value:
                    mask &= self._eval_filter_mask(df, subfilter)
            elif key == "$or":
                or_mask = pd.Series(False, index=df.index, dtype=bool)
                for subfilter in value:
                    or_mask |= self._eval_filter_mask(df, subfilter)
                mask &= or_mask
            else:
                for operator, operand in value.items():
                    mask &= self._eval_field_condition(df, key, operator, operand)

        return mask

    def _eval_field_condition(
        self,
        df: pd.DataFrame,
        field: str,
        operator: str,
        operand
    ) -> pd.Series:
        exists_mask: pd.Series | None = None

        if field in df.columns:
            series = df[field]
            exists_mask = series.notna().astype(bool)
        elif field.startswith("attributes."):
            extracted = self._extract_attribute_series(df, field)
            if extracted is None:
                if operator == "$exists":
                    return pd.Series(not operand, index=df.index, dtype=bool)
                return pd.Series(False, index=df.index, dtype=bool)
            series, exists_mask = extracted
        else:
            if operator == "$exists":
                return pd.Series(not operand, index=df.index, dtype=bool)
            return pd.Series(False, index=df.index, dtype=bool)

        if operator == "$exists":
            return exists_mask if operand else ~exists_mask

        if operator == "$eq":
            if operand is None:
                nulls = series.isna().astype(bool)
                return nulls & exists_mask if field.startswith("attributes.") else nulls
            target = self._coerce_operand_for_series(series, operand)
            if target is _MISSING:
                return pd.Series(False, index=df.index, dtype=bool)
            return self._safe_compare(series, target, lambda a, b: a == b)

        if operator == "$ne":
            if operand is None:
                return series.notna().astype(bool)
            target = self._coerce_operand_for_series(series, operand)
            if target is _MISSING:
                return series.notna().astype(bool)
            return (
                series.notna().astype(bool)
                & self._safe_compare(series, target, lambda a, b: a != b)
            )

        if operator in ("$gt", "$gte", "$lt", "$lte"):
            target = self._coerce_operand_for_series(series, operand)
            if target is _MISSING:
                return pd.Series(False, index=df.index, dtype=bool)
            comparators = {
                "$gt": lambda a, b: a > b,
                "$gte": lambda a, b: a >= b,
                "$lt": lambda a, b: a < b,
                "$lte": lambda a, b: a <= b,
            }
            return self._safe_compare(series, target, comparators[operator])

        if operator == "$in":
            targets = [
                self._coerce_operand_for_series(series, item) for item in operand
            ]
            targets = [item for item in targets if item is not _MISSING]
            if not targets:
                return pd.Series(False, index=df.index, dtype=bool)
            try:
                return series.isin(targets).fillna(False).astype(bool)
            except TypeError:
                return series.map(
                    lambda v: False if pd.isna(v) else any(v == t for t in targets)
                ).astype(bool)

        if operator == "$nin":
            targets = [
                self._coerce_operand_for_series(series, item) for item in operand
            ]
            targets = [item for item in targets if item is not _MISSING]
            try:
                in_mask = series.isin(targets).fillna(False).astype(bool)
            except TypeError:
                in_mask = series.map(
                    lambda v: False if pd.isna(v) else any(v == t for t in targets)
                ).astype(bool)
            return (series.notna().astype(bool) & ~in_mask).astype(bool)

        if operator == "$contains":
            return (
                series.astype("string")
                .str.contains(str(operand), regex=False, na=False)
                .astype(bool)
            )

        raise InvalidFilterError(f"Operador desconocido: {operator!r}")

    def _extract_attribute_series(
        self,
        df: pd.DataFrame,
        field: str
    ) -> tuple[pd.Series, pd.Series] | None:
        keys = field.split(".")[1:]
        if not keys or any(not k for k in keys):
            return None

        if "attributes" in df.columns:
            values = []
            exists_flags = []
            for raw_attr in df["attributes"]:
                current = self._parse_attributes(raw_attr)
                found = True
                for key in keys:
                    if isinstance(current, dict) and key in current:
                        current = current[key]
                    else:
                        found = False
                        current = None
                        break
                values.append(current)
                exists_flags.append(found)
            return (
                pd.Series(values, index=df.index),
                pd.Series(exists_flags, index=df.index, dtype=bool),
            )

        # Fallback a columnas promovidas (ej. unit_cost, reason, unit_price)
        if len(keys) == 1 and keys[0] in df.columns:
            series = df[keys[0]]
            return series, series.notna().astype(bool)

        return None

    @staticmethod
    def _coerce_operand_for_series(series: pd.Series, operand):
        if pd.api.types.is_datetime64_any_dtype(series) and isinstance(operand, str):
            parsed = pd.to_datetime(operand, utc=True, errors="coerce")
            return _MISSING if pd.isna(parsed) else parsed
        return operand

    @staticmethod
    def _safe_compare(series: pd.Series, operand, fn) -> pd.Series:
        try:
            res = fn(series, operand)
            return res.fillna(False).astype(bool)
        except TypeError:
            def _cmp(v):
                if v is None or (not isinstance(v, (dict, list, tuple)) and pd.isna(v)):
                    return False
                try:
                    return bool(fn(v, operand))
                except TypeError:
                    return False

            return series.map(_cmp).astype(bool)

    @staticmethod
    def _clean_text_series(series: pd.Series) -> pd.Series:
        def _normalize_item(val):
            if val is None or (not isinstance(val, (dict, list, tuple)) and pd.isna(val)):
                return pd.NA
            text = str(val).strip()
            if not text or text.lower() in ("nan", "none", "null", "nat"):
                return pd.NA
            return text

        return pd.Series(
            [_normalize_item(v) for v in series],
            index=series.index,
            dtype="string",
        )

    @staticmethod
    def _to_numeric_series(series: pd.Series, *, integer: bool = False) -> pd.Series:
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            numeric = pd.to_numeric(series, errors="coerce")
        else:
            def _prep(v):
                if v is None or isinstance(v, bool):
                    return None
                if not isinstance(v, (dict, list, tuple)) and pd.isna(v):
                    return None
                if isinstance(v, str):
                    cleaned = v.strip().replace("$", "").strip()
                    return cleaned if cleaned else None
                return v

            numeric = pd.to_numeric(series.map(_prep), errors="coerce")

        if integer:
            if numeric.notna().all() and not numeric.empty:
                if numeric.map(lambda x: math.isfinite(float(x)) and float(x).is_integer()).all():
                    return numeric.astype("int64")
            elif numeric.empty:
                return numeric.astype("int64")
            return numeric.astype("float64")

        return numeric.astype("float64")

    @staticmethod
    def _to_bool_series(series: pd.Series) -> pd.Series:
        true_tokens = {"true", "1", "1.0", "yes", "y", "si", "sí", "activo"}
        false_tokens = {"false", "0", "0.0", "no", "n", "inactivo"}

        values = []
        for v in series:
            if v is None or (not isinstance(v, (dict, list, tuple)) and pd.isna(v)):
                values.append(pd.NA)
            elif isinstance(v, bool):
                values.append(v)
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                if v == 1:
                    values.append(True)
                elif v == 0:
                    values.append(False)
                else:
                    values.append(pd.NA)
            else:
                token = str(v).strip().lower()
                if token in true_tokens:
                    values.append(True)
                elif token in false_tokens:
                    values.append(False)
                else:
                    values.append(pd.NA)

        result = pd.Series(values, index=series.index, dtype="boolean")
        if result.notna().all():
            return result.astype(bool)
        return result

    def _normalize_event_id_series(self, series: pd.Series) -> pd.Series:
        cleaned = self._clean_text_series(series)
        non_null = cleaned.dropna()
        if non_null.empty:
            return cleaned
        numeric = pd.to_numeric(non_null, errors="coerce")
        if numeric.notna().all() and numeric.map(lambda x: float(x).is_integer()).all():
            full_numeric = pd.to_numeric(cleaned, errors="coerce")
            if full_numeric.notna().all():
                return full_numeric.astype("int64")
            return full_numeric.astype("float64")
        return cleaned

    @staticmethod
    def _collect_optional_warnings(
        df: pd.DataFrame,
        kind: str,
        warnings: list[str]
    ) -> None:
        if df.empty:
            return
        optional_cols = (
            ("category", "stock", "unit_cost", "minimum_stock", "lead_time_days")
            if kind == "products"
            else ("reason", "unit_price", "unit_cost")
        )
        for col in optional_cols:
            if col in df.columns and df[col].isna().any():
                missing_count = int(df[col].isna().sum())
                warnings.append(
                    f"La columna opcional {col!r} tiene {missing_count} valor(es) faltante(s)."
                )

    # Devuelve los atributos de un evento o producto como diccionario (por si llegan como json)
    def _parse_attributes(self, value) -> dict:
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                return {}
            if isinstance(parsed, dict):
                return parsed
        return {}
