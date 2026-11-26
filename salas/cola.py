"""La cola de "Buscar partida": junta a quienes buscan, les propone una partida y, si todos
aceptan, arma la sala. Como en el League of Legends: se busca, aparece "¡Partida encontrada!"
y hay unos segundos para aceptar o rechazar.

Python puro, sin base, y con el cerrojo y el reloj de las salas (`Salas`). El tiempo corre
igual que en las salas: solo cuando alguien pregunta (`_avanzar`), sin hilos. Quien deja de
preguntar [SEGUNDOS_PARA_DESCONECTAR] segundos sale de la cola.

El MMR de cada uno lo pone quien llama (`entrar`): este módulo no sabe de la base.
"""

from dataclasses import dataclass, field

from .errores import ErrorDeSala

# Cuántos jugadores busca la cola según lo que lleva esperando el que más espera: al
# principio, partidas de 4; si no alcanza, de 3; y pasado el minuto, de cualquier tamaño
# (mínimo 2). Siempre toma hasta [MAXIMO_POR_PARTIDA] si ya hay tantos.
MAXIMO_POR_PARTIDA = 4
SEGUNDOS_PARA_BAJAR_A_3 = 30
SEGUNDOS_PARA_BAJAR_A_2 = 60
# Con quién se junta: a [VENTANA_DE_MMR] puntos de MMR, y 10 más por cada segundo de espera.
VENTANA_DE_MMR = 150
MMR_POR_SEGUNDO_DE_ESPERA = 10
SEGUNDOS_PARA_ACEPTAR = 15
# Cuánto sigue "lista" la partida (el código de la sala) para quien no la recogió todavía.
SEGUNDOS_DE_LISTA = 30
# Cuánto se ve el aviso de por qué se salió de la cola o de que alguien no aceptó.
SEGUNDOS_DE_AVISO = 12
SEGUNDOS_PARA_DESCONECTAR = 10

# Los motivos con que se sale de la cola sin querer (la app los traduce).
NO_ACEPTASTE = 'no_aceptaste'
RECHAZASTE = 'rechazaste'
SIN_RESPUESTA = 'sin_respuesta'
ALGUIEN_NO_ACEPTO = 'alguien_no_acepto'


@dataclass
class Buscador:
    usuario: str
    mmr: int
    desde: float
    ultimo_contacto: float
    # Por qué volvió a la cola (alguien no aceptó), y hasta cuándo se avisa.
    aviso: str | None = None
    aviso_hasta: float = 0.0


@dataclass
class Propuesta:
    buscadores: list[Buscador]
    vence: float
    aceptaron: set[str] = field(default_factory=set)

    def usuarios(self) -> list[str]:
        return [b.usuario for b in self.buscadores]


class Cola:
    def __init__(self, salas):
        self._salas = salas
        self._buscando: dict[str, Buscador] = {}
        self._propuestas: list[Propuesta] = []
        # usuario -> (código de la sala, hasta cuándo)
        self._listas: dict[str, tuple[str, float]] = {}
        # usuario -> (motivo, hasta cuándo): por qué ya no está en la cola
        self._fuera: dict[str, tuple[str, float]] = {}

    # ------------------------------------------------------------------ lo que hace la app

    def entrar(self, usuario: str, mmr: int) -> dict:
        """Se pone a buscar. Si ya buscaba, no cambia nada (conserva lo que lleva esperando)."""
        with self._salas._cerrojo:
            ahora = self._salas._reloj()
            self._avanzar(ahora)
            if self.esta_buscando(usuario):
                return self._estado(usuario, ahora)
            if self._salas._sala_activa_de(usuario, ahora) is not None:
                raise ErrorDeSala(
                    'ya_estas_en_una_sala', 'Todavía estás en una sala. Sal de ella para buscar partida.', 409
                )
            self._listas.pop(usuario, None)
            self._fuera.pop(usuario, None)
            self._buscando[usuario] = Buscador(usuario, mmr, ahora, ahora)
            self._avanzar(ahora)
            return self._estado(usuario, ahora)

    def estado(self, usuario: str) -> dict:
        """Cómo va la búsqueda. Preguntar cuenta como estar conectado."""
        with self._salas._cerrojo:
            ahora = self._salas._reloj()
            buscador = self._buscador(usuario)
            if buscador is not None:
                buscador.ultimo_contacto = ahora
            self._avanzar(ahora)
            return self._estado(usuario, ahora)

    def aceptar(self, usuario: str) -> dict:
        with self._salas._cerrojo:
            ahora = self._salas._reloj()
            self._avanzar(ahora)
            propuesta = self._propuesta_de(usuario)
            if propuesta is None:
                raise ErrorDeSala('sin_partida_encontrada', 'No hay ninguna partida para aceptar.', 409)
            propuesta.aceptaron.add(usuario)
            self._buscador(usuario).ultimo_contacto = ahora
            if len(propuesta.aceptaron) == len(propuesta.buscadores):
                self._armar_sala(propuesta, ahora)
            return self._estado(usuario, ahora)

    def rechazar(self, usuario: str) -> dict:
        """Rechaza la partida encontrada: sale de la cola, y los demás vuelven a ella."""
        with self._salas._cerrojo:
            ahora = self._salas._reloj()
            self._avanzar(ahora)
            propuesta = self._propuesta_de(usuario)
            if propuesta is None:
                raise ErrorDeSala('sin_partida_encontrada', 'No hay ninguna partida para rechazar.', 409)
            self._deshacer(propuesta, ahora, {usuario: RECHAZASTE})
            return self._estado(usuario, ahora)

    def salir(self, usuario: str) -> dict:
        """Deja de buscar. Si había una partida encontrada, cuenta como rechazarla. No hace
        nada si no estaba en la cola."""
        with self._salas._cerrojo:
            ahora = self._salas._reloj()
            self._avanzar(ahora)
            propuesta = self._propuesta_de(usuario)
            if propuesta is not None:
                self._deshacer(propuesta, ahora, {usuario: RECHAZASTE})
            self._buscando.pop(usuario, None)
            self._fuera.pop(usuario, None)
            return self._estado(usuario, ahora)

    # ------------------------------------------------------------------ lo que mira Salas

    def esta_buscando(self, usuario: str) -> bool:
        """Si [usuario] está en la cola (buscando o con una partida por aceptar). Sirve para que
        no cree ni se una a una sala a la vez."""
        return usuario in self._buscando

    def cuantos_buscan(self) -> int:
        return len(self._buscando)

    # ------------------------------------------------------------------ por dentro

    def _buscador(self, usuario: str) -> Buscador | None:
        return self._buscando.get(usuario)

    def _propuesta_de(self, usuario: str) -> Propuesta | None:
        return next((p for p in self._propuestas if usuario in p.usuarios()), None)

    def _estado(self, usuario: str, ahora: float) -> dict:
        propuesta = self._propuesta_de(usuario)
        if propuesta is not None:
            return {
                'estado': 'propuesta',
                'jugadores': len(propuesta.buscadores),
                'aceptaron': len(propuesta.aceptaron),
                'acepte': usuario in propuesta.aceptaron,
                'segundos': max(0, round(propuesta.vence - ahora)),
                'buscando': self.cuantos_buscan(),
            }
        buscador = self._buscando.get(usuario)
        if buscador is not None:
            return {
                'estado': 'buscando',
                'segundos': max(0, int(ahora - buscador.desde)),
                'buscando': self.cuantos_buscan(),
                'aviso': buscador.aviso if ahora < buscador.aviso_hasta else None,
            }
        lista = self._listas.get(usuario)
        if lista is not None:
            return {'estado': 'lista', 'codigo': lista[0], 'buscando': self.cuantos_buscan()}
        fuera = self._fuera.get(usuario)
        return {
            'estado': 'fuera',
            'buscando': self.cuantos_buscan(),
            'motivo': fuera[0] if fuera is not None else None,
        }

    def _avanzar(self, ahora: float) -> None:
        """Pone la cola al día con la hora: saca a los que dejaron de preguntar, deshace las
        propuestas vencidas y arma las que se puedan."""
        for usuario, (_, hasta) in list(self._listas.items()):
            if ahora >= hasta:
                del self._listas[usuario]
        for usuario, (_, hasta) in list(self._fuera.items()):
            if ahora >= hasta:
                del self._fuera[usuario]

        for buscador in list(self._buscando.values()):
            if ahora - buscador.ultimo_contacto > SEGUNDOS_PARA_DESCONECTAR:
                propuesta = self._propuesta_de(buscador.usuario)
                if propuesta is not None:
                    self._deshacer(propuesta, ahora, {buscador.usuario: SIN_RESPUESTA})
                self._buscando.pop(buscador.usuario, None)
                # Cuando vuelva a preguntar, sabrá por qué ya no está en la cola.
                self._fuera[buscador.usuario] = (SIN_RESPUESTA, ahora + SEGUNDOS_DE_AVISO)

        for propuesta in list(self._propuestas):
            if ahora >= propuesta.vence:
                faltan = {u: NO_ACEPTASTE for u in propuesta.usuarios() if u not in propuesta.aceptaron}
                self._deshacer(propuesta, ahora, faltan)

        self._emparejar(ahora)

    def _deshacer(self, propuesta: Propuesta, ahora: float, sacados: dict[str, str]) -> None:
        """Cancela una propuesta: los [sacados] salen de la cola (con su motivo) y los demás
        vuelven a ella con lo que llevaban esperando, avisados de que alguien no aceptó."""
        if propuesta not in self._propuestas:
            return
        self._propuestas.remove(propuesta)
        for buscador in propuesta.buscadores:
            if buscador.usuario in sacados:
                self._buscando.pop(buscador.usuario, None)
                self._fuera[buscador.usuario] = (sacados[buscador.usuario], ahora + SEGUNDOS_DE_AVISO)
            elif buscador.usuario in self._buscando:
                buscador.aviso = ALGUIEN_NO_ACEPTO
                buscador.aviso_hasta = ahora + SEGUNDOS_DE_AVISO

    def _armar_sala(self, propuesta: Propuesta, ahora: float) -> None:
        self._propuestas.remove(propuesta)
        usuarios = propuesta.usuarios()
        # Antes de crear la sala: mientras buscan, las salas no los dejan entrar en una.
        for usuario in usuarios:
            self._buscando.pop(usuario, None)
        try:
            sala = self._salas.crear_emparejada(usuarios)
        except ErrorDeSala:
            # No debería pasar (nadie busca estando en una sala), pero si pasa nadie se pierde:
            # todos vuelven a la cola con lo que llevaban esperando.
            for buscador in propuesta.buscadores:
                self._buscando[buscador.usuario] = buscador
                buscador.aviso = ALGUIEN_NO_ACEPTO
                buscador.aviso_hasta = ahora + SEGUNDOS_DE_AVISO
            return
        for usuario in usuarios:
            self._listas[usuario] = (sala.codigo, ahora + SEGUNDOS_DE_LISTA)

    def _emparejar(self, ahora: float) -> None:
        """Arma propuestas con quienes esperan, empezando por el que más espera."""
        while True:
            en_propuesta = {u for p in self._propuestas for u in p.usuarios()}
            libres = sorted(
                (b for b in self._buscando.values() if b.usuario not in en_propuesta),
                key=lambda b: (b.desde, b.usuario),
            )
            if len(libres) < 2:
                return
            # El que más espera primero; si con él no alcanza, se prueba con el siguiente.
            for desde in range(len(libres) - 1):
                grupo = self._grupo_para(libres[desde:], ahora)
                if grupo is not None:
                    self._propuestas.append(Propuesta(grupo, ahora + SEGUNDOS_PARA_ACEPTAR))
                    break
            else:
                return

    @staticmethod
    def _ventana(buscador: Buscador, ahora: float) -> float:
        return VENTANA_DE_MMR + MMR_POR_SEGUNDO_DE_ESPERA * (ahora - buscador.desde)

    def _grupo_para(self, libres: list[Buscador], ahora: float) -> list[Buscador] | None:
        """El grupo del que más espera, o `None` si todavía no hay con quién. Hacen falta
        4, 3 o 2 según cuánto espera, y se toman hasta 4 de los más cercanos en MMR."""
        base = libres[0]
        espera = ahora - base.desde
        hacen_falta = (
            MAXIMO_POR_PARTIDA if espera < SEGUNDOS_PARA_BAJAR_A_3 else 3 if espera < SEGUNDOS_PARA_BAJAR_A_2 else 2
        )
        # Dos buscadores se juntan si cualquiera de los dos ya aceptaría esa diferencia.
        candidatos = sorted(
            (
                b
                for b in libres[1:]
                if abs(b.mmr - base.mmr) <= max(self._ventana(base, ahora), self._ventana(b, ahora))
            ),
            key=lambda b: (abs(b.mmr - base.mmr), b.desde),
        )[: MAXIMO_POR_PARTIDA - 1]
        if len(candidatos) + 1 < hacen_falta:
            return None
        return [base, *candidatos]
