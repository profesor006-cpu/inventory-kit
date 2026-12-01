"""Excepciones de dominio para Inventory Kit."""

#Errores propios de la biblioteca.

#Se lanza en add() si el ID dado ya fue usado
class ProductAlreadyExistsError(ValueError):
    """Se lanza en add_one/add_many si el ID dado ya fue utilizado o pertenece a un producto histórico."""
    pass

#Se lanza si no existe un producto activo con el ID dado
class ProductNotFoundError(LookupError):
    """Se lanza si no existe un producto activo con el ID consultado."""
    pass

#Se lanza en remove() si se intenta sacar más unidades de las que hay
class InsufficientStockError(ValueError):
    """Se lanza en remove_one/remove_many si se intenta retirar más unidades del stock disponible."""
    pass

class StockLeftError(ValueError):
    """Se lanza en delete_one/delete_many si se intenta desactivar un producto que todavía tiene existencias > 0."""
    pass

class InvalidFilterError(ValueError):
    """Se lanza cuando un filtro estructurado no cumple con la sintaxis de compilación."""
    pass


class InvalidProjectionError(ValueError):
    """Se lanza cuando los campos solicitados en una proyección no son válidos."""
    pass


class InvalidSortError(ValueError):
    """Se lanza cuando la especificación de ordenamiento es inválida."""
    pass


class InsufficientDataError(ValueError):
    """Se lanza en el módulo estadístico cuando la fuente no posee los atributos requeridos (costos, precios, etc.)."""
    pass
