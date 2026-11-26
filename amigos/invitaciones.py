"""Las invitaciones a una sala: viven en memoria, como las salas, y duran poco. Si el servidor
se reinicia, se pierden (igual que las salas a las que invitan)."""

import threading
import time

SEGUNDOS_DE_INVITACION = 120


class Invitaciones:
    def __init__(self, reloj=time.monotonic):
        self._reloj = reloj
        self._cerrojo = threading.Lock()
        # para -> {de: (codigo, vence)}
        self._pendientes: dict[str, dict[str, tuple[str, float]]] = {}

    def invitar(self, de: str, para: str, codigo: str) -> None:
        with self._cerrojo:
            self._pendientes.setdefault(para, {})[de] = (codigo, self._reloj() + SEGUNDOS_DE_INVITACION)

    def de(self, para: str) -> list[tuple[str, str]]:
        """Las invitaciones vigentes para [para]: (quién invita, código), la más nueva primero."""
        with self._cerrojo:
            ahora = self._reloj()
            vigentes = {d: v for d, v in self._pendientes.get(para, {}).items() if v[1] > ahora}
            if vigentes:
                self._pendientes[para] = vigentes
            else:
                self._pendientes.pop(para, None)
            return [(d, c) for d, (c, _) in sorted(vigentes.items(), key=lambda e: -e[1][1])]

    def quitar(self, para: str, de: str) -> None:
        with self._cerrojo:
            pendientes = self._pendientes.get(para)
            if pendientes is not None:
                pendientes.pop(de, None)
                if not pendientes:
                    self._pendientes.pop(para, None)


# Las del servidor; las pruebas la cambian por una con reloj falso.
registro = Invitaciones()
