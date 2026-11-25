"""El rating y el rango después de cada partida."""

import random

import pytest

from clasificacion import ligas
from clasificacion.models import Clasificacion, Participacion

from .ayudantes import clasificada, cuenta, partida

pytestmark = pytest.mark.django_db


def _de(usuario: str) -> Clasificacion:
    return Clasificacion.objects.get(usuario__username=usuario)


def test_la_primera_partida_sube_el_rating_del_que_gana_y_baja_el_del_que_pierde():
    partida(('ana', 1), ('beto', 2))

    assert _de('ana').mu > 25 > _de('beto').mu
    assert _de('ana').sigma < 25 / 3 and _de('beto').sigma < 25 / 3, 'se duda menos de los dos'
    assert (_de('ana').partidas, _de('ana').victorias) == (1, 1)
    assert (_de('beto').partidas, _de('beto').victorias) == (1, 0)


def test_en_las_partidas_de_clasificacion_no_hay_rango_ni_cambio_de_lp():
    partida(('ana', 1), ('beto', 2))

    ana = Participacion.objects.get(nombre='ana')
    assert (ana.rango_antes, ana.rango_despues, ana.cambio) == ('', '', None)
    assert _de('ana').jugadas_de_clasificacion == 1


def test_al_terminar_la_quinta_entra_en_su_division_con_0_lp():
    for _ in range(4):
        partida(('ana', 1), ('beto', 2))
    assert Participacion.objects.filter(nombre='ana', rango_despues='').count() == 4

    partida(('ana', 1), ('beto', 2))

    quinta = Participacion.objects.filter(nombre='ana').order_by('-id').first()
    assert quinta.rango_despues != '' and quinta.lp_despues == 0
    assert _de('ana').jugadas_de_clasificacion == ligas.PARTIDAS_DE_CLASIFICACION
    assert ligas.Rango(_de('ana').indice_de_liga, 0).codigo == quinta.rango_despues
    assert _de('beto').indice_de_liga < _de('ana').indice_de_liga


def test_ganando_todas_las_de_clasificacion_se_entra_a_lo_sumo_en_platino_i():
    for _ in range(5):
        partida(('ana', 1), ('beto', 2), ('carla', 3))

    assert _de('ana').indice_de_liga <= ligas.INDICE_DE_PLATINO_I


def test_ya_clasificada_gana_y_pierde_lp_y_la_participacion_dice_como_estaba_y_como_quedo():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)

    partida(('ana', 1), ('beto', 2))

    ana = Participacion.objects.get(nombre='ana')
    beto = Participacion.objects.get(nombre='beto')
    assert (ana.rango_antes, ana.lp_antes) == ('plata-3', 40)
    assert ana.cambio > 0 and ana.lp_despues == 40 + ana.cambio
    assert beto.cambio < 0 and beto.lp_despues == 40 + beto.cambio
    assert (_de('ana').lp, _de('beto').lp) == (ana.lp_despues, beto.lp_despues)


def test_con_100_lp_se_sube_de_division_y_queda_anotado():
    clasificada('ana', 7, 95)
    clasificada('beto', 7, 30)

    partida(('ana', 1), ('beto', 2))

    ana = Participacion.objects.get(nombre='ana')
    assert ana.rango_antes == 'plata-3' and ana.rango_despues == 'plata-2'
    assert _de('ana').indice_de_liga == 8
    assert _de('ana').colchon == ligas.PARTIDAS_DE_COLCHON
    assert _de('ana').mejor_indice == 8


def test_con_menos_de_0_lp_se_baja_con_75():
    clasificada('ana', 7, 5)
    clasificada('beto', 7, 30)

    partida(('beto', 1), ('ana', 2))

    ana = Participacion.objects.get(nombre='ana')
    assert (ana.rango_antes, ana.rango_despues, ana.lp_despues) == ('plata-3', 'plata-4', ligas.LP_AL_BAJAR)
    assert (_de('ana').indice_de_liga, _de('ana').lp) == (6, ligas.LP_AL_BAJAR)
    assert _de('ana').mejor_indice == 7, 'la mejor liga no se pierde'


def test_recien_subida_no_baja_aunque_pierda_porque_tiene_colchon():
    clasificada('dani', 7, 5, colchon=2)
    clasificada('carla', 7, 30)

    partida(('carla', 1), ('dani', 2))

    assert (_de('dani').indice_de_liga, _de('dani').lp) == (7, 0)
    assert _de('dani').colchon == 1


def test_quien_se_fue_cuenta_como_ultimo_aunque_tuviera_mas_puntos():
    from clasificacion.guardado import guardar
    from salas.dominio import Participante, ResumenDePartida

    cuenta('ana')
    cuenta('beto')
    guardar(ResumenDePartida('SALIDA', 2, 'ultimo_jugador', (
        Participante('ana', 1, 5, 0, 'activo'),
        Participante('beto', 2, 40, 3, 'se_rindio'),
    )))

    assert _de('ana').mu > _de('beto').mu


def test_una_cuenta_borrada_no_cuenta_pero_los_demas_si():
    from clasificacion.guardado import guardar
    from salas.dominio import Participante, ResumenDePartida

    cuenta('ana')
    cuenta('beto')
    guardar(ResumenDePartida('SIN3', 2, 'tablero_lleno', (
        Participante('ana', 1, 9, 1, 'activo'),
        Participante('fantasma', 2, 7, 0, 'activo'),
        Participante('beto', 3, 3, 0, 'activo'),
    )))

    assert not Clasificacion.objects.filter(usuario__username='fantasma').exists()
    assert _de('ana').mu > _de('beto').mu


def test_con_una_sola_cuenta_viva_no_hay_contra_quien_y_no_se_toca_ningun_rating():
    from clasificacion.guardado import guardar
    from salas.dominio import Participante, ResumenDePartida

    cuenta('ana')
    guardar(ResumenDePartida('SOLA', 2, 'tablero_lleno', (
        Participante('ana', 1, 9, 1, 'activo'),
        Participante('fantasma', 2, 7, 0, 'activo'),
    )))

    assert not Clasificacion.objects.exists()


def test_borrar_la_cuenta_borra_su_clasificacion():
    partida(('ana', 1), ('beto', 2))

    cuenta('beto').delete()

    assert not Clasificacion.objects.filter(usuario__username='beto').exists()
    assert Clasificacion.objects.filter(usuario__username='ana').exists()


def test_los_empates_dan_lo_mismo_a_los_empatados():
    for usuario in ('ana', 'beto', 'carla'):
        clasificada(usuario, 7, 40)

    partida(('ana', 1), ('beto', 2), ('carla', 2))

    assert _de('beto').mu == pytest.approx(_de('carla').mu)
    assert Participacion.objects.get(nombre='beto').cambio == Participacion.objects.get(nombre='carla').cambio


def test_una_simulacion_de_partidas_deja_la_tabla_en_el_orden_de_la_habilidad_real():
    """Seis jugadores de habilidad fija juegan 250 partidas de 2 a 6 al azar: el que juega
    mejor tiene que terminar arriba, y el que juega peor, abajo."""
    azar = random.Random(11)
    habilidad = {'ana': 5.0, 'beto': 3.0, 'carla': 1.0, 'dani': 0.0, 'elena': -1.5, 'fede': -4.0}
    for _ in range(250):
        jugadores = azar.sample(sorted(habilidad), azar.randint(2, 6))
        rendimiento = {u: habilidad[u] + azar.gauss(0, 2.5) for u in jugadores}
        orden = sorted(jugadores, key=lambda u: -rendimiento[u])
        partida(*[(u, i + 1) for i, u in enumerate(orden)])

    por_rating = sorted(habilidad, key=lambda u: -_de(u).mu)
    assert por_rating[0] == 'ana'
    assert por_rating[-1] == 'fede'
    # Los dos de arriba son los dos mejores, y los dos de abajo, los dos peores.
    assert set(por_rating[:2]) == {'ana', 'beto'}
    assert set(por_rating[-2:]) == {'elena', 'fede'}
    # Y las ligas que se ven siguen ese orden en los extremos.
    assert (_de('ana').indice_de_liga, _de('ana').lp) > (_de('fede').indice_de_liga, _de('fede').lp)
