from salas import registro as modulo_registro
from salas.tests.ayudantes import NIVEL, REPARTO

from .conftest import cliente_de


def jugar_hasta_la_ronda_1(usuarios: list[str], *, emparejada: bool = True):
    """Las cuentas arman una partida y reparten, por la API, como la app. Por defecto la arma
    la cola (`emparejada`), que es la única que cuenta para la clasificación; con
    `emparejada=False` es una sala con código: crear, unirse, mapa y empezar.
    Devuelve (clientes por usuario, código)."""
    clientes = {u: cliente_de(u) for u in usuarios}
    if emparejada:
        codigo = modulo_registro.registro.crear_emparejada(usuarios, NIVEL).codigo
    else:
        anfitrion, *demas = usuarios
        codigo = clientes[anfitrion].post('/salas/', format='json').data['codigo']
        for u in demas:
            assert clientes[u].post(f'/salas/{codigo}/unirse/', format='json').status_code == 200
        assert clientes[anfitrion].post(f'/salas/{codigo}/mapa/', {'nivel': NIVEL}, format='json').status_code == 200
        assert clientes[anfitrion].post(f'/salas/{codigo}/empezar/', format='json').status_code == 200
    for u in usuarios:
        respuesta = clientes[u].post(f'/salas/{codigo}/preparacion/', {'valores': REPARTO}, format='json')
        assert respuesta.status_code == 200, respuesta.data
    return clientes, codigo


from itertools import count

from django.contrib.auth import get_user_model

from clasificacion.guardado import guardar
from clasificacion.models import Clasificacion
from salas.dominio import Participante, ResumenDePartida

_codigos = count(1)


def cuenta(usuario: str):
    return get_user_model().objects.get_or_create(username=usuario)[0]


def partida(*puestos: tuple[str, int], motivo: str = 'tablero_lleno'):
    """Guarda una partida ya terminada con [puestos]: (usuario, puesto), y la devuelve. Las
    cuentas se crean si no existen. Lo que se guarda es lo mismo que guardaría una sala."""
    participantes = tuple(
        Participante(usuario, puesto, puntos=20 - 3 * puesto, primeros=1 if puesto == 1 else 0, estado='activo')
        for usuario, puesto in puestos
    )
    for participante in participantes:
        cuenta(participante.usuario)
    return guardar(ResumenDePartida(f'P{next(_codigos):05d}', 2, motivo, participantes))


def clasificada(usuario: str, indice: int, lp: int = 0, *, mu: float | None = None, colchon: int = 0, **extra):
    """Una cuenta que ya terminó sus partidas de clasificación, en la división [indice]."""
    from clasificacion import ligas

    return Clasificacion.objects.update_or_create(
        usuario=cuenta(usuario),
        defaults={
            'indice_de_liga': indice,
            'lp': lp,
            'mu': 25 + (ligas.referencia_de(indice) - ligas.MMR_INICIAL) / ligas.MMR_POR_MU if mu is None else mu,
            'jugadas_de_clasificacion': ligas.PARTIDAS_DE_CLASIFICACION,
            'colchon': colchon,
            'mejor_indice': indice,
            **extra,
        },
    )[0]
