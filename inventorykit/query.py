import copy #Para devolver copias profundas del filtro
import math #Para rechazar Nan, Inf que no le gustan a SQL
from .exceptions import InvalidFilterError, InvalidProjectionError, InvalidSortError #Excepcion para filtro mal armado

#Agrupamos los comparadores por grupos
_COMPARISON_OPERATORS = {"$eq", "$ne", "$gt", "$gte", "$lt", "$lte"} # =, !=, >, >=, <, <=
_ORDERING_OPERATORS = {"$gt", "$gte", "$lt", "$lte"}
_MEMBERSHIP_OPERATORS = {"$in", "$nin"} #IN, NOT IN
_LOGICAL_OPERATORS = {"$and", "$or"}
_OTHER_OPERATORS = {"$exists", "$contains"}
_ALL_OPERATORS = (_COMPARISON_OPERATORS | _MEMBERSHIP_OPERATORS | _LOGICAL_OPERATORS | _OTHER_OPERATORS)
#Podemos importar _ALL_OPERATORS desde el query compiler luego

#True si value es int o float finito (bool da false)
def _is_number(value) -> bool:
    if type(value) is int:
        return True
    if type(value) is float:
        return math.isfinite(value)
    return False

#True si es None, bool, str o numero (lo que sabe usar json)
def _is_scalar(value) -> bool:
    if value is None or type(value) in (bool, str):
        return True
    return _is_number(value)

class Filter:
    #Recibe un dict al estilo del mongodb
    def __init__(self, conditions: dict) -> None:
        #Veamos que la forma sea valida
        self._validate_structure(conditions)
        #Guardamos la version normalizada
        self._conditions = self._parse_conditions(conditions)

    #Comprueba la estructura y composicion del filtro
    def _validate_structure(self, conditions: dict) -> None:
        if type(conditions) is not dict:
            raise InvalidFilterError("El filtro debe ser un diccionario.")
        for key, value in conditions.items(): #Recorremos cada par (clave, valor)
            #Las claves deben ser texto ...
            if type(key) is not str:
                raise InvalidFilterError("Las claves del filtro deben ser strings.")
            # ... no vacios (o solo espacios tampoco)
            if not key.strip():
                raise InvalidFilterError("El filtro tiene una clave vacía.")
            #Clave and o or
            if key in _LOGICAL_OPERATORS:
                #Su valor debe ser una lista con al menos un (sub)filtro
                if type(value) is not list or not value:
                    raise InvalidFilterError(f"{key} necesita una lista no vacía de subfiltros.")
                #Cada subfiltro debe seguir las mismas reglas
                for subfilter in value:
                    self._validate_structure(subfilter)
            #Clave empieza con $ pero no es de logica
            elif key.startswith("$"):
                #O es desconocido (va a llevar a un raise)
                self._validate_operator(key)
                #O esta mal ubicado (le hacemos raise tambien)
                raise InvalidFilterError(f"El operador {key} necesita un campo.")
            #Es un campo y su valor es un diccionario de operadores
            elif type(value) is dict:
                if not value: #diccionario vacio no me dice nada
                    raise InvalidFilterError(f"El campo {key!r} tiene un diccionario de operadores vacío.")
                operator_keys = []
                for k in value:
                    if type(k) is str and k.startswith("$"):
                        operator_keys.append(k)
                #Si alguna clave no es operador, el filtro es invalido
                if len(operator_keys) != len(value):
                    raise InvalidFilterError(f"El campo {key!r} debe usar solo operadores que empiecen con $")
            #Cualquier otro valor es una igualdad, se valida en validate operand
                
    #Rechaza operadores que no existen
    def _validate_operator(self, operator: str) -> None:
        if type(operator) is not str or operator not in _ALL_OPERATORS:
            raise InvalidFilterError(f"Operador desconocido: {operator!r}")

    #Comprueba que el valor recibido sea valido para el operator dado
    def _validate_operand(self, operator: str, value) -> None:
        #Existe el operador?
        self._validate_operator(operator)
        #Equals y Not equals aceptan cualquier valor simple (incluido None)
        if operator in ("$eq", "$ne"):
            if not _is_scalar(value):
                raise InvalidFilterError(f"{operator} necesita un valor simple (texto, número, bool o None).")
        # >, >=, <, <= aceptan numero o texto (no bool)
        elif operator in _ORDERING_OPERATORS:
            if not (_is_number(value) or type(value) is str):
                raise InvalidFilterError(f"{operator} necesita un número o un string, {value!r} no es válido")
        #In y Not in aceptar una lista (no vacia) de valores simples
        elif operator in _MEMBERSHIP_OPERATORS:
            if type(value) is not list or not value:
                raise InvalidFilterError(f"{operator} necesita una lista no vacía de valores simples")
            for item in value:
                if item is None or not _is_scalar(item): #Nota: No acepta None ya que IN (NULL) nunca coincide
                    raise InvalidFilterError(f"{operator} solo acepta strings, números o bool en la lista, {item!r} no es válido")
        #Exists solo acepta bool
        elif operator == "$exists":
            if type(value) is not bool:
                raise InvalidFilterError("$exists necesita un bool (True o False).")
        #Contains precisa un str no vacio
        elif operator == "$contains":
            if type(value) is not str or not value:
                raise InvalidFilterError("$contains necesita un string no vacío.")
        #And y Or precisan una lista no vacia de subfiltros (diccionarios)
        elif operator in _LOGICAL_OPERATORS:
            if type(value) is not list or not value:
                raise InvalidFilterError(f"{operator} necesita una lista no vacía de subfiltros.")
            for subfilter in value:
                if type(subfilter) is not dict:
                    raise InvalidFilterError(f"{operator} solo acepta diccionarios como subfiltros.")

    #Toda condicion de campo queda como {campo: {operador: valor}}
    #O sea normaliza el filtro
    def _parse_conditions(self, conditions: dict) -> dict:
        parsed = {}
        #Recorremos cada condicion del filtro
        for key, value in conditions.items():
            #And y Or: Verificamos y normalizamos recursivamente
            if key in _LOGICAL_OPERATORS:
                self._validate_operand(key, value)
                parsed_subfilters = []
                for subfilter in value:
                    parsed_subfilters.append(self._parse_conditions(subfilter))
                parsed[key] = parsed_subfilters
            #Si es un diccionario, son operadores aplicados a ese campo
            elif type(value) is dict:
                field_operators = {}
                for operator, operand in value.items():
                    #El operator debe ser valido
                    self._validate_operator(operator)
                    #And y or van a nivel de filtro: error
                    if operator in _LOGICAL_OPERATORS:
                        raise InvalidFilterError(f"{operator} no se puede usar dentro del campo {key!r}, tiene que ir a nivel del filtro")
                    #operand debe ser valido para el operator
                    self._validate_operand(operator, operand)
                    #Si el operand es una lista, guardamos una copia para no compartir el objeto con el usuario final
                    if type(operand) is list:
                        field_operators[operator] = list(operand)
                    #Si no es lista es inmutable, lo puedo guardar como está
                    else:
                        field_operators[operator] = operand
                parsed[key] = field_operators
            #Otro valor es una igualdad, se pasa a Equals
            else:
                self._validate_operand("$eq", value)
                parsed[key] = {"$eq": value}
        return parsed

    #Devuelve el filtro ya normalizado como diccionario
    #Nota: es una copia profunda, modificar (la copia) no altera el filter
    def to_dict(self) -> dict:
        return copy.deepcopy(self._conditions)

    #Para mostrar como se ve el filter con los print()
    def __repr__(self) -> str:
        return f"Filter({self._conditions!r})"

    #Dos filtros son iguales ssi sus formas normalizadas son iguales
    def __eq__(self, other):
        #El otro no es un filter
        if not isinstance(other, Filter):
            return NotImplemented
        #Comparamos
        return self._conditions == other._conditions

class Projection:
    def __init__(self, fields: dict) -> None:
        self._validate_fields(fields)
        self._validate_mode(fields)
        self._fields = fields.copy()

    def _validate_fields(self, fields: dict) -> None:
        if type(fields) is not dict:
            raise InvalidProjectionError(
                "La proyección debe ser un diccionario"
            )

        for field, value in fields.items():
            if type(field) is not str or not field.strip():
                raise InvalidProjectionError(
                    "Nombre de campo inválido"
                )

            if type(value) is not int or value not in (0, 1):
                raise InvalidProjectionError(
                    "Los valores deben ser 0 o 1"
                )


    def _validate_mode(self, fields: dict) -> None:
        if len(set(fields.values())) > 1:
            raise InvalidProjectionError(
                "No se puede mezclar inclusión y exclusión"
            )

    def to_dict(self) -> dict:
        return self._fields.copy()


class Sort:
    def __init__(self, fields: dict) -> None:
        self._validate_fields(fields)

        for direction in fields.values():
            self._validate_direction(direction)

        self._fields = fields.copy()

    def _validate_fields(self, fields: dict) -> None:
            if type(fields) is not dict:
                raise InvalidSortError(
                "Sort debe ser un diccionario"
            )

            for field in fields:
                if type(field) is not str or not field.strip():
                    raise InvalidSortError(
                    "Nombre de campo inválido"
                )

    def _validate_direction(self, direction: int) -> None:
        if type(direction) is not int or direction not in (1, -1):
            raise InvalidSortError(
                "La dirección debe ser 1 o -1"
            )

    def to_dict(self) -> dict:
        return self._fields.copy()


class _QueryCompiler:
    _PRODUCT_FIELDS = (
        "id", "name", "category",
        "description", "attributes",
        "active", "stock"
    )

    _EVENT_FIELDS = (
        "id", "product_id", "type",
        "quantity", "timestamp", "attributes"
    )

    def _resolve_field(self, field: str, entity: str, error_type=ValueError) -> str:
        if entity == "products":
            fields = self._PRODUCT_FIELDS
        elif entity == "events":
            fields = self._EVENT_FIELDS
        else:
            raise ValueError("Entidad inválida")

        if field in fields:
            return f'q."{field}"'

        if field.startswith("attributes."):
            keys = field.split(".")[1:]

            if any(
                not key or '"' in key or "\\" in key
                or any(ord(c) < 32 for c in key)
                for key in keys
            ):
                raise error_type("Ruta JSON inválida")

            path = "$" + "".join(f'."{key}"' for key in keys)
            path = path.replace("'", "''")

            return f"json_extract(q.attributes, '{path}')"

        raise error_type(f"Campo inválido: {field}")


    def _compile_filter(self, filter: Filter | None, entity: str) -> tuple[str, list]:
        if filter is None:
            return "1", []

        conditions = []
        parameters = []

        for field, value in filter.to_dict().items():

            if field in ("$and", "$or"):
                sql, params = self._compile_logical(
                    field, value, entity
                )

                conditions.append(sql)
                parameters.extend(params)

            else:
                for operator, operand in value.items():
                    sql, params = self._compile_condition(
                        field, operator, operand, entity
                    )

                    conditions.append(sql)
                    parameters.extend(params)

        return " AND ".join(conditions) or "1", parameters


    def _compile_condition(self, field: str, operator: str, value, entity: str) -> tuple[str, list]:
        column = self._resolve_field(field, entity, InvalidFilterError)

        comparisons = {
            "$eq": "=",
            "$ne": "!=",
            "$gt": ">",
            "$gte": ">=",
            "$lt": "<",
            "$lte": "<="
        }

        if field.startswith("attributes."):
            json_type = column.replace(
                "json_extract(", "json_type(", 1
            )
        else:
            json_type = None

        if operator == "$exists":
            if json_type is None:
                return ("1" if value else "0"), []

            condition = "IS NOT NULL" if value else "IS NULL"
            return f"{json_type} {condition}", []

        if value is None and operator in ("$eq", "$ne"):
            if json_type is not None:
                comparison = "=" if operator == "$eq" else "!="
                return f"{json_type} {comparison} 'null'", []

            condition = "IS NULL" if operator == "$eq" else "IS NOT NULL"
            return f"{column} {condition}", []

        if operator in comparisons:
            symbol = comparisons[operator]
            return f"{column} {symbol} ?", [value]

        if operator in ("$in", "$nin"):
            placeholders = ", ".join("?" for _ in value)

            symbol = "IN" if operator == "$in" else "NOT IN"

            return (
                f"{column} {symbol} ({placeholders})",
                list(value)
            )

        if operator == "$contains":
            return f"instr({column}, ?) > 0", [value]

        raise ValueError(f"Operador inválido: {operator}")

    def _compile_logical(self, operator: str, conditions: list, entity: str) -> tuple[str, list]:
        fragments = []
        parameters = []

        if operator not in ("$and", "$or"):
            raise ValueError("Operador lógico inválido")

        separator = " AND " if operator == "$and" else " OR "

        for condition in conditions:
            sql, params = self._compile_filter(
                Filter(condition), entity
            )

            fragments.append(f"({sql})")
            parameters.extend(params)

        return f"({separator.join(fragments)})", parameters

    def _compile_projection(self, projection: Projection | None, entity: str) -> str:
        fields = (
            self._PRODUCT_FIELDS
            if entity == "products"
            else self._EVENT_FIELDS
        )

        if projection is None or not projection.to_dict():
            selected = fields

        else:
            requested = projection.to_dict()

            for field in requested:
                self._resolve_field(field, entity, InvalidProjectionError)

            if 1 in requested.values():
                selected = list(requested)

            else:
                if any(
                    field.startswith("attributes.")
                    for field in requested
                ):
                    raise InvalidProjectionError(
                        "Exclusión parcial de JSON no implementada"
                    )

                selected = [
                    field for field in fields
                    if field not in requested
                ]

        if not selected:
            raise InvalidProjectionError(
                "La proyección no devuelve ningún campo"
            )

        columns = []

        for field in selected:
            expression = self._resolve_field(field, entity, InvalidProjectionError)
            alias = field.replace('"', '""')
            columns.append(f'{expression} AS "{alias}"')

        return ", ".join(columns)


    def _compile_sort(self, sort: Sort | None, entity: str) -> str:
        fields = sort.to_dict() if sort is not None else {}

        ordering = []

        for field, direction in fields.items():
            column = self._resolve_field(field, entity, InvalidSortError)
            order = "ASC" if direction == 1 else "DESC"

            ordering.append(f"{column} {order}")

        if "id" not in fields:
            ordering.append('q."id" ASC')

        return "ORDER BY " + ", ".join(ordering)


    def _compile_pagination(self, limit: int | None, skip: int) -> tuple[str, list]:
        if limit is not None:
            if type(limit) is not int or limit < 0:
                raise ValueError("Limit inválido")

        if type(skip) is not int or skip < 0:
            raise ValueError("Skip inválido")

        if limit is not None:
            return "LIMIT ? OFFSET ?", [limit, skip]

        if skip > 0:
            return "LIMIT -1 OFFSET ?", [skip]

        return "", []

    def _compile_query(self, entity: str, filter: Filter | None = None, projection: Projection | None = None, sort: Sort | None = None, limit: int | None = None, skip: int = 0, include_inactive: bool = False) -> tuple[str, list]:
        if entity == "products":
            source = """
                (
                    SELECT p.*,
                           COALESCE(s.stock, 0) AS stock
                    FROM products p
                    LEFT JOIN (
                        SELECT product_id,
                               SUM(CASE type
                                   WHEN 'STOCK_RECEIVED'
                                       THEN quantity
                                   WHEN 'STOCK_ADJUSTED_IN'
                                       THEN quantity
                                   WHEN 'STOCK_REMOVED'
                                       THEN -quantity
                                   WHEN 'STOCK_ADJUSTED_OUT'
                                       THEN -quantity
                                   ELSE 0
                               END) AS stock
                        FROM events
                        GROUP BY product_id
                    ) s ON p.id = s.product_id
                ) AS q
            """

        elif entity == "events":
            source = "events AS q"

        else:
            raise ValueError("Entidad inválida")

        select = self._compile_projection(projection, entity)
        where, params = self._compile_filter(filter, entity)
        order = self._compile_sort(sort, entity)
        pagination, page_params = self._compile_pagination(
            limit, skip
        )

        if entity == "products" and not include_inactive:
            where = f"q.active = 1 AND ({where})"

        sql = f"""
            SELECT {select}
            FROM {source}
            WHERE {where}
            {order}
            {pagination}
        """

        return sql.strip(), params + page_params

