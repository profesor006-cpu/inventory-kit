
from __future__ import annotations

import pandas as pd
import json
import requests
from .inventory import Inventory
from .query import Filter, Projection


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

    @classmethod
    def from_inventory(cls, inventory: Inventory) -> InventoryData:
        if not isinstance(inventory, Inventory):
            raise TypeError("Se esperaba una instancia de Inventory")

        instance = cls()
        instance._inventory = inventory

        return instance

    @classmethod
    def from_csv(cls, path: str, mapping: dict, kind: str) -> InventoryData:
        if kind not in ("products", "events", "sales"):
            raise ValueError("Invalid kind")
        df = cls._load_csv(path)
        df = cls._rename_columns(df, mapping)
        instance = cls()
        instance._df = df
        instance._source = "csv"
        instance._path = path
        instance._mapping = mapping
        instance._kind = kind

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
            if kind not in ("products", "events", "sales"):
                raise ValueError("Invalid kind")
            data = cls._fetch_api(url)
            records = cls._extract_json_records(data, records_path)
            df = pd.DataFrame.from_records(records)
            df = cls._rename_columns(df, mapping)
            instance = cls()
            instance._df = df
            instance._source = "api"
            instance._url = url
            instance._mapping = mapping
            instance._kind = kind
            instance._records_path = records_path

            return instance

    @classmethod
    def from_dataframe(
        cls,
        df: pd.DataFrame,
        mapping: dict,
        kind: str
    ) -> InventoryData:
        if kind not in ("products", "events", "sales"):
            raise ValueError("Invalid kind")
        if not isinstance(df, pd.DataFrame):
            raise TypeError("Expected a DataFrame")
        df = cls._rename_columns(df, mapping)
        instance = cls()
        instance._df = df
        instance._source = "dataframe"
        instance._mapping = mapping
        instance._kind = kind

        return instance
         

    def get_products(
        self,
        filter: Filter | None = None,
        projection: Projection | None = None
    ) -> pd.DataFrame:
        products = self._query_inventory_products(filter, projection)
        return self._products_to_dataframe(products)

    def get_events(
        self,
        filter: Filter | None = None,
        projection: Projection | None = None
    ) -> pd.DataFrame:
        events = self._query_inventory_events(filter, projection)
        return self._events_to_dataframe(events)

    def get_stock_at(
        self,
        timestamp: str,
        filter: Filter | None = None
    ) -> pd.DataFrame:
        # Pendiente de aclarar la integración con Inventory.stock_at,
        # que necesita id y timestamp.
        pass

    def clean(self) -> None:
        pass

    def validate(self) -> dict:
        pass

    def refresh(self) -> None:
        if self._source == "csv":
            df = self._load_csv(self._path)
            df = self._rename_columns(df, self._mapping)
            self._df = df
        elif self._source == "api":
            data = self._fetch_api(self._url)
            records = self._extract_json_records(data, self._records_path)
            df = pd.DataFrame.from_records(records)
            self._df = self._rename_columns(df, self._mapping)

    def _load_csv(self, path: str) -> pd.DataFrame:
        df = pd.read_csv(path, dtype=str)
        return df

    def _fetch_api(self, url: str) -> dict | list:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        py = response.json()
        if isinstance(py, (dict, list)):
            return py
        else:
            raise ValueError("Invalid JSON structure")

    def _extract_json_records(
        self,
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
        else:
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
            return pd.DataFrame()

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
            return pd.DataFrame()

        df = pd.DataFrame.from_records(events)

        #Statics necesita reason, unit_price y unit_cost como columnas.
        #En inventory son atributos del evento
        for name in ("reason", "unit_price", "unit_cost"):
            if name in df.columns:
                continue
            values = []
            for record in events:
                #Atributos del evento (si es que tiene / se pueden leer)
                attributes = self._parse_attributes(record.get("attributes"))
                #Si el evento no tiene el atributo que preciso, queda como None (dato desconocido)
                values.append(attributes.get(name))
            df[name] = values

        #Ya que precios y costos son numeros, si no tengo alguno lo dejo en NaN
        for name in ("unit_price", "unit_cost"):
            df[name] = pd.to_numeric(df[name], errors="coerce")

        #El formato comun pide la fecha como datetime (en el sqlite es un texto)
        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

        return df

    def _rename_columns(
        self,
        df: pd.DataFrame,
        mapping: dict
    ) -> pd.DataFrame:
        df = df.rename(columns=mapping)
        return df

    def _normalize_types(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> pd.DataFrame:
        pass

    def _normalize_dates(self, df: pd.DataFrame) -> pd.DataFrame:
        pass

    def _normalize_event_types(self, df: pd.DataFrame) -> pd.DataFrame:
        #Nota: Para la tarea 10:
        #los tipos quedan con los valores de EventType (STOCK_RECEIVED, STOCK_REMOVED, STOCK_ADJUSTED_IN, STOCK_ADJUSTED_OUT); la dirección la da el tipo y quantity es positiva.
        pass

    def _handle_missing_values(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> pd.DataFrame:
        pass

    def _handle_duplicates(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> pd.DataFrame:
        pass

    def _validate_schema(
        self,
        df: pd.DataFrame,
        kind: str
    ) -> None:
        pass

    def _validate_references(
        self,
        products: pd.DataFrame,
        events: pd.DataFrame
    ) -> None:
        pass

    def _filter_dataframe(
        self,
        df: pd.DataFrame,
        filter: Filter | None
    ) -> pd.DataFrame:
        pass

    def _project_dataframe(
        self,
        df: pd.DataFrame,
        projection: Projection | None
    ) -> pd.DataFrame:
        pass

    #Devuelve los atributos de un evento como diccionario (por si llegan como json)
    def _parse_attributes(self, value) -> dict:
        #Si ya es un diccionario dejo quieto
        if isinstance(value, dict):
            return value
        #Es texto: Lo intento leer como json
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                #Texto no json -> vacio
                return {}
            if isinstance(parsed, dict):
                return parsed
        #Vacio / None / otra cosa -> sin atributos
        return {}