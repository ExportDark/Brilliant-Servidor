"""Las ligas y los Puntos de Liga (LP), como en el League of Legends de 2013 a 2018.

Python puro, sin Django: son solo cuentas, y se prueban aparte.

- **Las ligas:** Bronce, Plata, Oro, Platino y Diamante, cada una con divisiones de la V a
  la I (25 divisiones en total), y Maestro, sin divisiones. Retador no se guarda: son los 3
  de Maestro con más LP, y se calcula al leer la tabla.
- **El MMR** es un número oculto que sale del rating de OpenSkill (`mmr_de`). Cada división
  tiene un MMR de referencia (`referencia_de`); cuánto se gana o se pierde en una partida
  depende de qué tan lejos está el MMR de la división en la que se juega.
- **Los LP** van de 0 a 100. Con 100 se sube de división; con menos de 0 se baja (con un
  colchón de unas partidas después de subir).
- **Al empezar** hay 5 partidas de clasificación, sin rango a la vista. Al terminar la quinta
  se entra en la división que le toca al MMR, con 0 LP y como mucho en Platino I.
"""

from dataclasses import dataclass

LIGAS = ('bronce', 'plata', 'oro', 'platino', 'diamante')
NOMBRES = {
    'bronce': 'Bronce',
    'plata': 'Plata',
    'oro': 'Oro',
    'platino': 'Platino',
    'diamante': 'Diamante',
    'maestro': 'Maestro',
    'retador': 'Retador',
}
DIVISIONES_POR_LIGA = 5
# Bronce V es el 0 y Diamante I el 24; Maestro es el 25.
INDICE_DE_MAESTRO = len(LIGAS) * DIVISIONES_POR_LIGA
INDICE_DE_PLATINO_I = 4 * DIVISIONES_POR_LIGA - 1
INDICE_DE_DIAMANTE_I = INDICE_DE_MAESTRO - 1

PARTIDAS_DE_CLASIFICACION = 5
LP_PARA_SUBIR = 100
# Al bajar de división se empieza con estos LP: no se cae al fondo.
LP_AL_BAJAR = 75
# Después de subir, estas partidas no se baja aunque se pierda: se queda en 0.
PARTIDAS_DE_COLCHON = 3

# El MMR de una cuenta nueva (mu = 25), y cuánto vale cada punto de mu.
MMR_INICIAL = 1000
MMR_POR_MU = 40
MMR_DE_BRONCE_V = 700
MMR_POR_DIVISION = 60
MMR_DE_MAESTRO = 2200

# Con un RETADOR se compite entre los mejores de Maestro.
CUANTOS_RETADORES = 3
LP_PARA_RETADOR = 100

# Cuánto se gana o se pierde: hasta este tope en un duelo de 2, y con un ajuste según qué
# tan lejos está el MMR de la división (cada AJUSTE_POR_MMR puntos de diferencia, un
# 100 % más o menos, entre la mitad y una vez y media).
LP_MAXIMOS = 20
AJUSTE_POR_MMR = 300
LP_MINIMOS = 3


@dataclass(frozen=True)
class Rango:
    """Una división (`indice`, de 0 a 25) y los LP que lleva en ella."""

    indice: int
    lp: int

    @property
    def liga(self) -> str:
        return 'maestro' if self.indice >= INDICE_DE_MAESTRO else LIGAS[self.indice // DIVISIONES_POR_LIGA]

    @property
    def division(self) -> int | None:
        """5 (la más baja) a 1 (la más alta); `None` en Maestro."""
        if self.indice >= INDICE_DE_MAESTRO:
            return None
        return DIVISIONES_POR_LIGA - self.indice % DIVISIONES_POR_LIGA

    @property
    def codigo(self) -> str:
        """Para guardar: "oro-2", "maestro"."""
        return self.liga if self.division is None else f'{self.liga}-{self.division}'

    @property
    def nombre(self) -> str:
        return NOMBRES[self.liga] if self.division is None else f'{NOMBRES[self.liga]} {_ROMANOS[self.division]}'


_ROMANOS = {1: 'I', 2: 'II', 3: 'III', 4: 'IV', 5: 'V'}


def indice_de(codigo: str) -> int:
    """Lo contrario de `Rango.codigo`."""
    if codigo == 'maestro':
        return INDICE_DE_MAESTRO
    liga, _, division = codigo.partition('-')
    return LIGAS.index(liga) * DIVISIONES_POR_LIGA + (DIVISIONES_POR_LIGA - int(division))


def mmr_de(mu: float) -> int:
    """El MMR oculto, a partir del rating (mu) de OpenSkill: 1000 con mu = 25."""
    return round(MMR_INICIAL + MMR_POR_MU * (mu - 25))


def referencia_de(indice: int) -> int:
    """El MMR de referencia de una división: el de quien "merece" estar ahí."""
    if indice >= INDICE_DE_MAESTRO:
        return MMR_DE_MAESTRO
    return MMR_DE_BRONCE_V + MMR_POR_DIVISION * indice


def indice_para(mmr: int) -> int:
    """La división que le toca a [mmr] al terminar las partidas de clasificación: la de
    referencia más cercana, y como mucho Platino I."""
    cercana = round((mmr - MMR_DE_BRONCE_V) / MMR_POR_DIVISION)
    return max(0, min(INDICE_DE_PLATINO_I, cercana))


def puestos_promedio(puestos: list[int]) -> list[float]:
    """El puesto de cada uno, promediando entre los empatados: con [1, 2, 2, 4] los dos
    segundos ocupan el 2.º y el 3.º, y cada uno cuenta como 2,5."""
    promedios = []
    for puesto in puestos:
        iguales = puestos.count(puesto)
        promedios.append(puesto + (iguales - 1) / 2)
    return promedios


def _acotar(valor: float, minimo: float, maximo: float) -> float:
    return max(minimo, min(maximo, valor))


def lp_de_la_partida(jugadores: int, puesto_promedio: float, mmr: int, indice: int) -> int:
    """Cuántos LP gana (o pierde, si es negativo) quien quedó en [puesto_promedio] de
    [jugadores], con [mmr] jugando en la división [indice].

    Base: de +20 al primero a −20 al último, en línea recta (con 2 jugadores, ±20; con 6,
    +20, +12, +4, −4, −12, −20). Después, ajustada por el MMR: si está por encima de su
    división gana más y pierde menos; si está por debajo, al revés. Quien está por encima
    de la mitad gana al menos 3, y quien está por debajo, pierde al menos 3."""
    if jugadores < 2:
        return 0
    base = 2 * LP_MAXIMOS * ((jugadores - puesto_promedio) / (jugadores - 1) - 0.5)
    if abs(base) < 1e-9:
        return 0
    diferencia = (mmr - referencia_de(indice)) / AJUSTE_POR_MMR
    if base > 0:
        return max(LP_MINIMOS, round(base * _acotar(1 + diferencia, 0.5, 1.5)))
    return min(-LP_MINIMOS, round(base * _acotar(1 - diferencia, 0.5, 1.5)))


@dataclass(frozen=True)
class Cambio:
    """Lo que pasó con el rango después de una partida."""

    rango: Rango
    colchon: int
    # 'sube', 'baja' o None.
    movimiento: str | None
    # Cuántos LP se movieron de verdad. Es lo que se le muestra al jugador: puede ser menos
    # que lo que le tocaba si lo frenó el colchón o el suelo (Bronce V), o si subió o bajó de
    # división (entonces es lo que le tocaba).
    aplicado: int = 0
    # Qué lo frenó: 'colchon' (acaba de subir), 'suelo' (Bronce V) o None.
    proteccion: str | None = None


def aplicar(rango: Rango, colchon: int, delta: int) -> Cambio:
    """Suma [delta] LP al [rango] y sube o baja de división si toca. [colchon] son las
    partidas que quedan sin poder bajar (después de haber subido)."""
    lp = rango.lp + delta
    indice = rango.indice
    if lp >= LP_PARA_SUBIR and indice < INDICE_DE_MAESTRO:
        indice += 1
        return Cambio(Rango(indice, lp - LP_PARA_SUBIR), PARTIDAS_DE_COLCHON, 'sube', delta)
    if lp < 0:
        if colchon > 0 or indice == 0:
            # Se queda en 0: lo que perdió de verdad es lo que tenía.
            proteccion = 'suelo' if indice == 0 else 'colchon'
            return Cambio(Rango(indice, 0), max(0, colchon - 1), None, -rango.lp, proteccion)
        return Cambio(Rango(indice - 1, LP_AL_BAJAR), 0, 'baja', delta)
    return Cambio(Rango(indice, lp), max(0, colchon - 1), None, delta)


def retadores(maestros: list[tuple[int, int]]) -> set[int]:
    """Quiénes son Retador entre los de Maestro. [maestros] son (id, LP); son Retador los
    [CUANTOS_RETADORES] con más LP, y solo si llegaron a [LP_PARA_RETADOR]."""
    mejores = sorted(maestros, key=lambda m: (-m[1], m[0]))[:CUANTOS_RETADORES]
    return {identificador for identificador, lp in mejores if lp >= LP_PARA_RETADOR}
