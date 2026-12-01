"""La tabla de clasificación: el orden de los jugadores, por páginas, y qué puesto tiene cada uno.

El orden es el rango más alto primero (la división y, dentro de ella, los LP), con el rating
oculto y el nombre como desempates. Los Retador (a lo sumo 3, que se calculan al leer) van
siempre al principio. Todo el orden vive aquí para que la tabla, mi puesto y la búsqueda
nunca se contradigan.
"""

from django.db.models import Count, Q

from . import ligas
from .models import Clasificacion

# Las ligas por las que se puede filtrar, de la más alta a la más baja.
LIGAS_DE_LA_TABLA = ('retador', 'maestro', 'diamante', 'platino', 'oro', 'plata', 'bronce')


def _en_orden(consulta):
    return consulta.select_related('usuario').order_by('-indice_de_liga', '-lp', '-mu', 'usuario__username')


def clasificados():
    """Quienes ya terminaron sus partidas de clasificación, sin ningún orden."""
    return Clasificacion.objects.filter(jugadas_de_clasificacion__gte=ligas.PARTIDAS_DE_CLASIFICACION)


def clasificandose():
    """Quienes están jugando sus partidas de clasificación de esta temporada (con al menos una)."""
    return Clasificacion.objects.filter(
        jugadas_de_clasificacion__gt=0, jugadas_de_clasificacion__lt=ligas.PARTIDAS_DE_CLASIFICACION,
    )


def _los_retadores(retadores: set[int]) -> list[Clasificacion]:
    return list(_en_orden(clasificados().filter(usuario_id__in=retadores)))


def _sin_los_retadores(retadores: set[int]):
    return clasificados().exclude(usuario_id__in=retadores)


def _rango_de_indices(liga: str) -> tuple[int, int]:
    """El primer y el último índice de división de [liga] (Maestro es el 25 y más)."""
    if liga == 'maestro':
        return ligas.INDICE_DE_MAESTRO, 10_000
    primero = ligas.LIGAS.index(liga) * ligas.DIVISIONES_POR_LIGA
    return primero, primero + ligas.DIVISIONES_POR_LIGA - 1


def pagina(desde: int, cuantos: int, retadores: set[int], liga: str | None = None) -> list[tuple[int, Clasificacion]]:
    """Los clasificados de la posición [desde] (de 0) en adelante, como (puesto, cuenta).
    Con [liga], solo los de esa liga y [desde] cuenta dentro de ella; el puesto siempre es el
    de toda la tabla."""
    arriba = _los_retadores(retadores)
    if liga == 'retador':
        return [(desde + i + 1, c) for i, c in enumerate(arriba[desde:desde + cuantos])]
    resto = _en_orden(_sin_los_retadores(retadores))
    if liga is None:
        filas = [(desde + i + 1, c) for i, c in enumerate(arriba[desde:desde + cuantos])]
        faltan = cuantos - len(filas)
        if faltan > 0:
            salto = max(0, desde - len(arriba))
            filas += [
                (len(arriba) + salto + i + 1, c) for i, c in enumerate(resto[salto:salto + faltan])
            ]
        return filas
    primero, ultimo = _rango_de_indices(liga)
    mas_altos = _sin_los_retadores(retadores).filter(indice_de_liga__gt=ultimo).count()
    de_la_liga = resto.filter(indice_de_liga__gte=primero, indice_de_liga__lte=ultimo)
    base = len(arriba) + mas_altos + desde
    return [(base + i + 1, c) for i, c in enumerate(de_la_liga[desde:desde + cuantos])]


def puesto_de(cuenta: Clasificacion, retadores: set[int], arriba: list[Clasificacion] | None = None) -> int | None:
    """El puesto de [cuenta] en toda la tabla, o `None` si todavía no terminó su clasificación.
    [arriba] son los Retador ya leídos en orden (para no leerlos otra vez al pedir varios puestos)."""
    if cuenta.jugadas_de_clasificacion < ligas.PARTIDAS_DE_CLASIFICACION:
        return None
    if arriba is None:
        arriba = _los_retadores(retadores)
    if cuenta.usuario_id in retadores:
        return 1 + [c.usuario_id for c in arriba].index(cuenta.usuario_id)
    delante = _sin_los_retadores(retadores).filter(
        Q(indice_de_liga__gt=cuenta.indice_de_liga)
        | Q(indice_de_liga=cuenta.indice_de_liga, lp__gt=cuenta.lp)
        | Q(indice_de_liga=cuenta.indice_de_liga, lp=cuenta.lp, mu__gt=cuenta.mu)
        | Q(
            indice_de_liga=cuenta.indice_de_liga, lp=cuenta.lp, mu=cuenta.mu,
            usuario__username__lt=cuenta.usuario.get_username(),
        )
    ).count()
    return len(arriba) + delante + 1


def conteo_por_liga(retadores: set[int]) -> dict[str, int]:
    """Cuántos clasificados hay en cada liga (los Retador no se cuentan como Maestro)."""
    por_indice = dict(clasificados().values_list('indice_de_liga').annotate(n=Count('id')))
    conteo = {'retador': len(retadores)}
    conteo['maestro'] = sum(n for i, n in por_indice.items() if i >= ligas.INDICE_DE_MAESTRO) - len(retadores)
    for liga in LIGAS_DE_LA_TABLA[2:]:
        primero, ultimo = _rango_de_indices(liga)
        conteo[liga] = sum(n for i, n in por_indice.items() if primero <= i <= ultimo)
    return conteo


def en_clasificacion(desde: int, cuantos: int) -> list[Clasificacion]:
    """Quienes siguen en sus partidas de clasificación: primero los que van más adelantados."""
    return list(
        clasificandose().select_related('usuario').order_by('-jugadas_de_clasificacion', 'usuario__username')[
            desde:desde + cuantos
        ]
    )


def buscar(texto: str, cuantos: int, retadores: set[int]):
    """Los jugadores cuyo nombre contiene [texto] (sin distinguir mayúsculas): primero los
    clasificados con su puesto real, y después los que siguen en clasificación."""
    de_la_tabla = _en_orden(clasificados().filter(usuario__username__icontains=texto))[:cuantos]
    arriba = _los_retadores(retadores)
    nuevos = [(puesto_de(c, retadores, arriba), c) for c in de_la_tabla]
    # Los Retador van primero también aquí.
    nuevos.sort(key=lambda par: par[0])
    clasificandose_ = list(
        _en_orden(clasificandose().filter(usuario__username__icontains=texto)).order_by(
            '-jugadas_de_clasificacion', 'usuario__username',
        )[:cuantos]
    )
    return nuevos, clasificandose_
