from __future__ import annotations

from .data import InventoryData
from .exceptions import InsufficientDataError
from .models import EventType
from .query import Filter

import pandas as pd


#Dia, semana, mess
_FREQUENCIES = ("D", "W", "M")
_SALE_REASON = "sale"
#Los tipos de eventos que cambian el stock
_MOVEMENT_TYPES = (
    EventType.STOCK_RECEIVED,
    EventType.STOCK_REMOVED,
    EventType.STOCK_ADJUSTED_IN,
    EventType.STOCK_ADJUSTED_OUT,
)
#1 si suma unidades, -1 si resta
_STOCK_EFFECT_SIGN = {
    EventType.STOCK_RECEIVED: 1,
    EventType.STOCK_REMOVED: -1,
    EventType.STOCK_ADJUSTED_IN: 1,
    EventType.STOCK_ADJUSTED_OUT: -1,
}
_INITIAL_STOCK_TYPE = "INITIAL_STOCK"
_LOW_DEMAND_DAILY_THRESHOLD = 0.0

class InventoryStatistics:
    def __init__(self, data: InventoryData) -> None:
        #Nota: Para la tarea 10 se precisa: Guardar el InventoryData recibido en self._data.
        pass

    #Productos más vendidos del período, de mayor a menor cantidad vendida
    #De forma predeterminada es un "top 10"
    def top_products(self, start: str, end: str, limit: int = 10) -> pd.DataFrame:
        #El limite tiene que ser un entero positivo
        self._validate_limit(limit)
        #Ventas del periodo
        sales = self._get_sales(start, end)
        #Ventas por producto
        by_product = self._group_by_product(sales)
        #Ordenamos de mayor a menor
        #Nota: Si hay empate ordena por id menor a mayor
        by_product = by_product.sort_values(["units_sold", "product_id"], ascending=[False, True])
        #Nos quedamos con los (limit) primeros (mas vendidos)
        top = by_product.head(limit)
        #Agregamos el nombre y la categoria de cada producto
        result = self._merge_product_information(top)
        return result[["product_id", "name", "category", "units_sold", "sales_count"]].reset_index(drop=True)

    #Productos menos vendidos en el periodo
    #Incluye los que no vendieron nada (si hay catalogo)
    def least_sold_products(self, start: str, end: str, limit: int = 10) -> pd.DataFrame:
        self._validate_limit(limit)
        sales = self._get_sales(start, end)
        by_product = self._group_by_product(sales)
        products = self._data.get_products()
        #Hay catalogo si existe la columna id y tiene al menos un producto
        has_catalog = ("id" in products.columns) and (not products.empty)
        #Con catálogo -> Consideramos todos los productos, asi aparecen tambien los que no vendieron
        if has_catalog:
            #Lista de ids del catalogo, sin repetidos y como texto (para conservar los ceros iniciales)
            catalog = pd.DataFrame({"product_id": products["id"].astype("string")}).drop_duplicates()
            #Unimos con las ventas -> los productos sin ventas quedan con NaN
            result = catalog.merge(by_product, on="product_id", how="left")
            #Sin ventas significa 0 unidades y 0 ventas
            result["units_sold"] = result["units_sold"].fillna(0).astype("int64")
            result["sales_count"] = result["sales_count"].fillna(0).astype("int64")
        #Sin catálogo -> no sabemos que productos no vendieron: solo se muestran los que tuvieron ventas.
        else:
            result = by_product
        #Ordenamos de menor a mayor
        #Nota: Si hay empate, se ordena por id (menor a mayor)
        result = result.sort_values(["units_sold", "product_id"], ascending=[True, True])
        #Nos quedamos con los (limit) primeros (menos vendidos)
        result = result.head(limit)
        #Agregamos el nombre y la categoria de cada producto
        result = self._merge_product_information(result)
        return result[["product_id", "name", "category", "units_sold", "sales_count"]].reset_index(drop=True)

    #Rotacion de cada producto (O sea, unidades vendidas dividido el stock medio diario del periodo)
    def stock_turnover(self, start: str, end: str) -> pd.DataFrame:
        #Ventas del periodo
        sales = self._get_sales(start, end)
        by_product = self._group_by_product(sales)
        #Evolucion del stock en el periodo
        evolution = self.stock_evolution(start, end)
        #Stock al cierre de cada dia del periodo, para cada producto
        daily_stock = self._build_daily_stock(evolution, start, end)
        average = self._calculate_average_stock(daily_stock)
        result = average.merge(by_product[["product_id", "units_sold"]], on="product_id", how="left")
        #Un producto sin ventas vendio 0 unidades
        result["units_sold"] = result["units_sold"].fillna(0).astype("int64")
        #Dividimos solo si el stock medio es >0
        #Si no, queda vacio (NaN)
        valid_average = result["average_stock"].where(result["average_stock"] > 0)
        #Rotación = unidades vendidas / stock medio diario
        result["turnover"] = result["units_sold"] / valid_average
        #Orden fijo por id
        result = result.sort_values("product_id")
        result = self._merge_product_information(result)
        return result[["product_id", "name", "category", "units_sold", "average_stock", "turnover"]].reset_index(drop=True)

    #Productos con stock >0 y sin (o con poca) demanda en los ultimos "days" dias
    def dead_stock(self, days: int) -> pd.DataFrame:
        if type(days) is not int:
            raise TypeError("Los días no son de tipo int")
        if days <= 0:
            raise ValueError("Los días son iguales o menores a 0")
        #El periodo va desde hace "days" dias hasta este instante
        end_ts = pd.Timestamp.now(tz="UTC")
        start_ts = end_ts - pd.Timedelta(days=days)
        #Las funciones de ventas reciben el periodo como texto
        start = start_ts.isoformat()
        end = end_ts.isoformat()
        sales = self._get_sales(start, end)
        demand = self._calculate_daily_demand(sales, start, end)
        current = self._get_current_stock()
        #Unimos el stock con la demanda -> los productos que no aparecen en las ventas no tuvieron demanda.
        result = current.merge(demand[["product_id", "daily_demand"]], on="product_id", how="left")
        result["daily_demand"] = result["daily_demand"].fillna(0.0)
        #Stock muerto = hay stock (mayor que 0) y la demanda diaria no supera el umbral (por defecto 0).
        is_dead = (result["stock"] > 0) & (result["daily_demand"] <= _LOW_DEMAND_DAILY_THRESHOLD)
        dead = result[is_dead]
        #Primero los que más stock tienen parado
        #Nota: Si empatan por id
        dead = dead.sort_values(["stock", "product_id"], ascending=[False, True])
        dead = self._merge_product_information(dead)
        return dead[["product_id", "name", "category", "stock", "daily_demand"]].reset_index(drop=True)

    #Ventas agrupadas por dia, semana o mes
    #Incluye los periodos sin ventas
    def sales_by_period(self, start: str, end: str, frequency: str = "D") -> pd.DataFrame:
        code = self._normalize_frequency(frequency)
        #Ventas del periodo
        sales = self._get_sales(start, end)
        #Agrupamos las ventas por periodo
        #Nota: Solo aparecen los periodos que tuvieron ventas
        grouped = self._group_by_period(sales, code)
        #Lmites del periodo pedido en UTC (el final es exclusivo).
        start_ts, end_ts = self._period_bounds(start, end)
        #Todos los periodos entre start y end -> se pasa a "sin zona horaria" porque los Period no la guardan.
        last_moment = end_ts - pd.Timedelta(microseconds=1)
        all_periods = pd.period_range(start=start_ts.tz_localize(None), end=last_moment.tz_localize(None), freq=code)
        #Fecha de inicio de cada periodo (en UTC)
        all_starts = all_periods.start_time.tz_localize("UTC")
        #Reindexamos asi los periodos sin ventas aparecen en 0
        result = grouped.set_index("period").reindex(all_starts)
        result = result.fillna(0).astype("int64")
        result.index.name = "period"
        return result.reset_index()

    #Periodos de mayor actividad (mas unidades vendidas)
    def peak_periods(self, start: str, end: str, frequency: str = "D") -> pd.DataFrame:
        #Cantidad de periodos que se devuelven
        top_size = 5
        #Ventas por periodo (con los periodos vacios incluidos).
        by_period = self.sales_by_period(start, end, frequency)
        #Descartamos los períodos sin ventas
        active = by_period[by_period["units_sold"] > 0].copy()
        #Orden de mayor a menor cantidad vendida
        #Nota: Si hay empate queda primero el periodo mas antiguo
        active = active.sort_values(["units_sold", "period"], ascending=[False, True])
        #Posicion en el ranking
        #Nota: Los empates comparten posicion (1 = el periodo de mas ventas)
        active["rank"] = active["units_sold"].rank(method="min", ascending=False).astype("int64")
        #Nos quedamos solo con los primeros 5
        active = active.head(top_size)
        return active[["rank", "period", "units_sold", "sales_count"]].reset_index(drop=True)

    #Resumen de movimientos del periodo (entradas, salidas, ajustes)
    def movement_summary(self, start: str, end: str) -> pd.DataFrame:
        #Movimientos de stock del periodo
        movements = self._get_movements(start, end)
        #Filas del resumen, una por tipo de movimiento
        rows = []
        #Recorremos los cuatro tipos en orden fijo
        for movement_type in _MOVEMENT_TYPES:
            #Movimientos de este tipo
            subset = movements[movements["type"] == movement_type]
            #Unidades totales de este tipo (0 si no hubo ninguno).
            units = int(subset["quantity"].sum())
            #Efecto en el stock: positivo si suma unidades y negativo si resta.
            stock_effect = _STOCK_EFFECT_SIGN[movement_type] * units
            #Agregamos la fila del resumen
            rows.append({
                "type": movement_type,
                "movement_count": len(subset),
                "units": units,
                "stock_effect": stock_effect,
            })
        #Armamos el DataFrame
        return pd.DataFrame(rows, columns=["type", "movement_count", "units", "stock_effect"])

    #Stock al inicio del periodo y evolucion cronologica del stock de cada producto
    def stock_evolution(self, start: str, end: str) -> pd.DataFrame:
        movements = self._get_movements(start, end)
        #Saldo de cada producto justo antes del inicio del período.
        initial = self._get_initial_stock(start)
        start_ts, end_ts = self._period_bounds(start, end)
        #Serie con el saldo inicial, indexada por producto
        initial_by_product = initial.set_index("product_id")["stock"]
        #Copiamos los movimientos y dejamos el id de producto como texto.
        changes = movements.copy()
        changes["product_id"] = changes["product_id"].astype("string")
        #Cambio de stock con signo: positivo si suma unidades, negativo si resta.
        signs = changes["type"].map(_STOCK_EFFECT_SIGN)
        changes["stock_change"] = (signs * changes["quantity"]).astype("int64")
        changes["initial_stock"] = changes["product_id"].map(initial_by_product).fillna(0)
        #Saldo despues de cada movimiento
        changes["stock"] = (changes.groupby("product_id")["stock_change"].cumsum() + changes["initial_stock"]).astype("int64")
        id_parts = [initial["product_id"], changes["product_id"]]
        products = self._data.get_products()
        if "id" in products.columns:
            id_parts.append(products["id"].astype("string"))
        all_ids = pd.concat(id_parts, ignore_index=True).drop_duplicates().sort_values().reset_index(drop=True)
        #Una fila de saldo inicial por producto
        opening = pd.DataFrame({"product_id": all_ids})
        opening["stock"] = opening["product_id"].map(initial_by_product).fillna(0).astype("int64")
        opening["timestamp"] = start_ts
        opening["type"] = _INITIAL_STOCK_TYPE
        opening["stock_change"] = 0
        #Marca para que, a igual fecha, el saldo inicial vaya antes que los movimientos
        opening["_order"] = 0
        changes["_order"] = 1
        #Columnas que se conservan de cada parte
        columns = ["product_id", "timestamp", "type", "stock_change", "stock", "_order"]
        #Juntamos saldos iniciales y movimientos
        evolution = pd.concat([opening[columns], changes[columns]], ignore_index=True)
        #Orden cronologico
        evolution = evolution.sort_values(["timestamp", "_order"], kind="stable").reset_index(drop=True)
        evolution = evolution.drop(columns="_order")
        evolution = self._merge_product_information(evolution)
        return evolution[["product_id", "name", "category", "timestamp", "type", "stock_change", "stock"]]

    def inventory_value(self) -> pd.DataFrame:
        pass

    def abc_analysis(self, start: str, end: str, a_threshold: float = 0.8, b_threshold: float = 0.95) -> pd.DataFrame:
        pass

    def minimum_stock(self, start: str, end: str, safety_days: int = 0) -> pd.DataFrame:
        pass

    def restock_recommendations(self, start: str, end: str, coverage_days: int, safety_days: int = 0) -> pd.DataFrame:
        pass

    def _require_columns(self, df: pd.DataFrame, columns: list[str]) -> None:
        ##Nota: tarea10: que lance InsufficientDataError nombrando las columnas que faltan.
        pass

    def _validate_period(self, start: str, end: str) -> None:
        #Nota: Para la tarea 10 se precisa: Que lance ValueError si start/end no son fechas válidas o si start es posterior a end.
        #Nota: Para la tarea 10 se precsa: El día de "end" se toma completo cuando viene sin hora (ej. "2026-01-31").
        #Nota: (para t11) que acepte strings ISO con hora y zona horaria
        pass

    #Ventas del periodo: Salidas de stock cuyo motivo es sale
    #Perdidas y ajustes no cuentan
    def _get_sales(self, start: str, end: str) -> pd.DataFrame:
        self._validate_period(start, end)
        #Limites del peroodo en UTC (el final es exclusivo).
        start_ts, end_ts = self._period_bounds(start, end)
        events = self._data.get_events(Filter({"type": EventType.STOCK_REMOVED}))
        #Si no hay ninguna salida de stock, no hay ventas: tabla vacía con las columnas correctas.
        if events.empty:
            return self._empty_events()
        self._require_columns(events, ["id", "product_id", "timestamp", "type", "quantity", "reason"])
        #Si hay salidas pero ninguna tiene motivo, no hay forma de distinguir ventas de perdidas
        if len(events) > 0 and events["reason"].isna().all():
            raise InsufficientDataError( "No se pueden calcular ventas: ninguna salida de stock tiene el motivo (reason) registrado.")
        #Pasamos la fecha a datetime UTC
        timestamps = pd.to_datetime(events["timestamp"], utc=True)
        #Motivo en minusculas y sin espacios, para que "Sale " cuente como "sale".
        reasons = events["reason"].astype("string").str.strip().str.lower()
        #Eventos dentro del período
        in_period = (timestamps >= start_ts) & (timestamps < end_ts)
        #Eventos que son salidas de stock con motivo "sale"
        is_sale = (events["type"] == EventType.STOCK_REMOVED) & (reasons == _SALE_REASON).fillna(False)
        mask = (in_period & is_sale).astype(bool)
        #Copiamos solo las filas elegidas
        sales = events[mask].copy()
        #Guardamos la fecha (es UTC)
        sales["timestamp"] = timestamps[mask]
        #Se ordenan por orden cronologico
        #Nota: Si coinciden se ordenan por id
        return sales.sort_values(["timestamp", "id"]).reset_index(drop=True)

    #Movimientos de stock del periodo; entradas, salidas, ajustes
    def _get_movements(self, start: str, end: str) -> pd.DataFrame:
        self._validate_period(start, end)
        start_ts, end_ts = self._period_bounds(start, end)
        events = self._data.get_events(Filter({"type": {"$in": list(_MOVEMENT_TYPES)}}))
        #Si no hay ningún movimiento, tabla vacía con las columnas correctas.
        if events.empty:
            return self._empty_events()
        self._require_columns(events, ["id", "product_id", "timestamp", "type", "quantity"])
        #Fecha a datetime utc
        timestamps = pd.to_datetime(events["timestamp"], utc=True)
        #Eventos en el periodo
        in_period = (timestamps >= start_ts) & (timestamps < end_ts)
        #Eventos de los que mueven stock
        is_movement = events["type"].isin(list(_MOVEMENT_TYPES))
        mask = (in_period & is_movement).astype(bool)
        #Guardamos las filas elegidas y la fecha
        movements = events[mask].copy()
        movements["timestamp"] = timestamps[mask]
        #Por orden cronologico
        #Si coinciden: id
        return movements.sort_values(["timestamp", "id"]).reset_index(drop=True)

    #Stock actual de cada producto
    def _get_current_stock(self) -> pd.DataFrame:
        products = self._data.get_products()
        #Si no hay producto no hay stock que informar: tabla vacia
        if products.empty:
            return pd.DataFrame({
                "product_id": pd.Series(dtype="string"),
                "stock": pd.Series(dtype="int64"),
            })
        #No hay columna de stock -> no se que hay en existencia
        self._require_columns(products, ["id", "stock"])
        #Si hay productos pero no se el stock de ninguno no puedo calcular nada
        if len(products) > 0 and products["stock"].isna().all():
            raise InsufficientDataError("No se puede conocer el stock actual: la fuente no informa existencias.")
        #tabla con id ystock
        current = pd.DataFrame({
            "product_id": products["id"].astype("string"),
            "stock": products["stock"],
        })
        #Un registro x producto. Stock desconocido queda vacio
        current = current.drop_duplicates(subset="product_id")
        return current.reset_index(drop=True)

    #Stock de cada producto "justo antes de start"
    #O sea, la suma de todos los movimientos anteriores
    #PD: Prods sin movs ant no aparecen (stock inicial 0)
    def _get_initial_stock(self, start: str) -> pd.DataFrame:
        start_ts = pd.to_datetime(start, utc=True)
        events = self._data.get_events(Filter({"type": {"$in": list(_MOVEMENT_TYPES)}}))
        #No hay movimiento -> No hay saldo anterior -> Tabla vacia
        if events.empty:
            return pd.DataFrame({
                "product_id": pd.Series(dtype="string"),
                "stock": pd.Series(dtype="int64"),
            })
        self._require_columns(events, ["id", "product_id", "timestamp", "type", "quantity"])
        timestamps = pd.to_datetime(events["timestamp"], utc=True)
        #Movimientos de stock antes de start
        before_mask = ((timestamps < start_ts) & events["type"].isin(list(_MOVEMENT_TYPES))).astype(bool)
        before = events[before_mask].copy()
        #No hay movimientos anteriores -> Tabla vacia
        if before.empty:
            return pd.DataFrame({
                "product_id": pd.Series(dtype="string"),
                "stock": pd.Series(dtype="int64"),
            })
        signs = before["type"].map(_STOCK_EFFECT_SIGN)
        before["signed_quantity"] = signs * before["quantity"]
        before["product_id"] = before["product_id"].astype("string")
        #Stock por producto = Suma de sus cantidades con signo
        initial = before.groupby("product_id", as_index=False).agg(stock=("signed_quantity", "sum"))
        initial["stock"] = initial["stock"].astype("int64")
        return initial

    #Suma las ventas de cada producto    
    def _group_by_product(self, df: pd.DataFrame) -> pd.DataFrame:
        #Sin ventas devolvemos una tabla vacia pero con las columnas y tipos correctos.
        if df.empty:
            return pd.DataFrame({
                "product_id": pd.Series(dtype="string"),
                "units_sold": pd.Series(dtype="int64"),
                "sales_count": pd.Series(dtype="int64"),
            })
        #Copiamos y dejamos el id como texto (así no se pierden los ceros iniciales)
        sales = df.copy()
        sales["product_id"] = sales["product_id"].astype("string")
        #Por producto: unidades vendidas (suma de quantity) y cantidad de ventas (filas).
        grouped = sales.groupby("product_id", as_index=False).agg(
            units_sold=("quantity", "sum"),
            sales_count=("quantity", "size"),
        )
        grouped["units_sold"] = grouped["units_sold"].astype("int64")
        return grouped

    #Suma las ventas por periodo
    def _group_by_period(self, df: pd.DataFrame, frequency: str) -> pd.DataFrame:
        code = self._normalize_frequency(frequency)
        #Sin ventas devolvemos una tabla vacía pero con las columnas y tipos correctos
        if df.empty:
            return pd.DataFrame({
                "period": pd.Series(dtype="datetime64[ns, UTC]"),
                "units_sold": pd.Series(dtype="int64"),
                "sales_count": pd.Series(dtype="int64"),
            })
        #Pasamos la fecha de utc a sin zona horaria, ya que Period no guarda eso
        naive = df["timestamp"].dt.tz_convert("UTC").dt.tz_localize(None)
        #Cada venta se asigna a su periodo y nos quedamos con la fecha de inicio de ese período.
        sales = df.copy()
        sales["period"] = naive.dt.to_period(code).dt.start_time
        #Por período: unidades vendidas y cantidad de ventas
        grouped = sales.groupby("period", as_index=False).agg(
            units_sold=("quantity", "sum"),
            sales_count=("quantity", "size"),
        )
        #Volvemos a marcar la fecha como UTC
        grouped["period"] = grouped["period"].dt.tz_localize("UTC")
        grouped["units_sold"] = grouped["units_sold"].astype("int64")
        return grouped

    #Agrega el nombre y la categoria de cada producto a un DataFrame que tiene la columna product_id
    def _merge_product_information(self, df: pd.DataFrame) -> pd.DataFrame:
        products = self._data.get_products()
        #Armamos la tabla de nombres y categorias con la columna id
        if "id" in products.columns:
            wanted = ["id"]
            for column in ("name", "category"):
                if column in products.columns:
                    wanted.append(column)
            info = products[wanted].copy()
        #Si no tenemos columna id no podemos relacionar: Usamos una tabla vacia
        #No deberiamos llegar a este else nunca creo pero bueno
        else:
            info = pd.DataFrame({"id": pd.Series(dtype="string")})
        #El id del producto se llama product_id en los resultados
        info = info.rename(columns={"id": "product_id"})
        #Ids como texto en ambas tablas para que coincidan (y se conserven los ceros iniciales).
        info["product_id"] = info["product_id"].astype("string")
        #Un solo registro por producto
        info = info.drop_duplicates(subset="product_id")
        #Copiamos el DataFrame recibido con su id también como texto
        base = df.copy()
        base["product_id"] = base["product_id"].astype("string")
        #Unimos conservando todas las filas originales y su orden
        merged = base.merge(info, on="product_id", how="left")
        #Si la fuente no trae name o category, la columna queda vacía (dato desconocido)
        for column in ("name", "category"):
            if column not in merged.columns:
                merged[column] = None
        return merged

    #Demanda diaria de cada producto: unidades vendidas / dias del periodo
    def _calculate_daily_demand(self, sales: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
        start_ts, end_ts = self._period_bounds(start, end)
        #Duracion del período en días (puede tener decimales si start/end traen hora)
        period_days = (end_ts - start_ts) / pd.Timedelta(days=1)
        #Como me van a dar dias negativos no sean malo
        if period_days <= 0:
            raise ValueError("El período no tiene duración: start tiene que ser anterior a end")
        demand = self._group_by_product(sales)
        demand["days"] = period_days
        demand["daily_demand"] = demand["units_sold"] / period_days
        return demand[["product_id", "units_sold", "days", "daily_demand"]]

    #Stock medio de cada producto
    def _calculate_average_stock(self, stock: pd.DataFrame) -> pd.DataFrame:
        self._require_columns(stock, ["product_id", "stock"])
        #Sin datos -> Tabla vacia con la estructura adecuada
        if stock.empty:
            return pd.DataFrame({
                "product_id": pd.Series(dtype="string"),
                "average_stock": pd.Series(dtype="float64"),
            })
        #Promedio del stock de cada producto sobre todos los dias del periodo
        average = stock.groupby("product_id", as_index=False).agg(average_stock=("stock", "mean"))
        return average

    def _calculate_revenue(self, sales: pd.DataFrame) -> pd.DataFrame:
        pass

    def _calculate_inventory_cost(self, products: pd.DataFrame) -> pd.DataFrame:
        pass

    def _calculate_cumulative_percentage(self, revenue: pd.DataFrame) -> pd.DataFrame:
        pass

    def _classify_abc(self, revenue: pd.DataFrame, a_threshold: float, b_threshold: float) -> pd.DataFrame:
        pass

    def _calculate_reorder_point(self, demand: pd.DataFrame, safety_days: int) -> pd.DataFrame:
        pass

    def _calculate_restock_quantity(self, demand: pd.DataFrame, coverage_days: int, safety_days: int) -> pd.DataFrame:
        pass

    #-----Funciones auxiliares-----
    #Comprueba que el limite sea un entero positivo
    def _validate_limit(self, limit: int) -> None:
        if type(limit) is not int:
            raise TypeError("El límite no es de tipo int")
        if limit <=0:
            raise ValueError("El límite es igual o menor a 0")

    #Cpmprueba la frecuencia y la devuelve normalizada
    def _normalize_frequency(self, frequency: str) -> str:
        #Tiene que ser un str
        if type(frequency) is not str:
            raise TypeError("La frecuencia debe ser un string: 'D', 'W' o 'M'")
        code = frequency.strip().upper()
        if code not in _FREQUENCIES:
            raise ValueError(f"Frecuencia inválida: {frequency!r}. Usá 'D' (día), 'W' (semana) o 'M' (mes)")
        return code

    #Convierte start y end a datetime UTC. Devuelve (inicio (inclusivo), fin (exclusivo))
    def _period_bounds(self, start: str, end:str) -> tuple[pd.Timestamp, pd.Timestamp]:
        start_ts = pd.to_datetime(start, utc=True)
        end_ts = pd.to_datetime(end, utc=True)
        end_text = str(end).strip()
        #Si es solo fecha
        if len(end_text) <= 10:
            #Incluimos el dia completo (hasta medianoche basicamente)
            end_ts = end_ts + pd.Timedelta(days=1)
        #Con hora
        else:
            #incluimos hasta el instante exacto
            end_ts = end_ts + pd.Timedelta(microseconds=1)
        return start_ts, end_ts

    #Arma el stock al cierre de cada dia del periodo para cada producto, a partir de stock_evolution
    #Retorna: Columnas product_id, day, stock
    def _build_daily_stock(self, evolution: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
        start_ts, end_ts = self._period_bounds(start, end)
        last_moment = end_ts - pd.Timedelta(microseconds=1)
        days = pd.date_range(start=start_ts.floor("D"), end=last_moment.floor("D"), freq="D")
        #Sin evolucion -> Tabla vacia
        if evolution.empty:
            return pd.DataFrame({
                "product_id": pd.Series(dtype="string"),
                "day": pd.Series(dtype="datetime64[ns, UTC]"),
                "stock": pd.Series(dtype="int64"),
            })
        work = evolution[["product_id", "timestamp", "stock"]].copy()
        work["day"] = work["timestamp"].dt.floor("D")
        #Stock de cierre de cada dia (el ultimo que tenga, porq las filas ya estan en orden cronologico)
        closing = work.groupby(["product_id", "day"])["stock"].last()
        table = closing.unstack("day")
        #Todos los dias del periodos, si no hubo movimientos quedan vacios
        table = table.reindex(columns=days)
        #Si un dia no hubo movimientos queda con el mismo stock que el dia anterior
        table = table.ffill(axis=1)
        table.columns.name = "day"
        #Una fila por producto y dia
        daily = table.reset_index().melt(id_vars="product_id", var_name="day", value_name="stock")
        daily = daily.dropna(subset=["stock"])
        daily["stock"] = daily["stock"].astype("int64")
        daily["product_id"] = daily["product_id"].astype("string")
        return daily.reset_index(drop=True)

    #Tabla de eventos vacia, con las columnas y tipos del formato comun.
    def _empty_events(self) -> pd.DataFrame:
        return pd.DataFrame({
            "id": pd.Series(dtype="int64"),
            "product_id": pd.Series(dtype="string"),
            "timestamp": pd.Series(dtype="datetime64[ns, UTC]"),
            "type": pd.Series(dtype="string"),
            "quantity": pd.Series(dtype="int64"),
            "reason": pd.Series(dtype="string"),
        })