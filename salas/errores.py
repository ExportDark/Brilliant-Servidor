"""El error de las salas y de la cola."""


class ErrorDeSala(Exception):
    """Un pedido que no se puede cumplir. [codigo] es estable (la app decide qué decir
    con él), [estado_http] es el código HTTP que le toca."""

    def __init__(self, codigo: str, mensaje: str, estado_http: int = 400, **detalles):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.estado_http = estado_http
        self.detalles = detalles
