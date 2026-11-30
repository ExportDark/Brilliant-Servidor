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


def _guardar_con_salidas(codigo, motivo, ronda, *participantes):
    from clasificacion.guardado import guardar
    from salas.dominio import Participante, ResumenDePartida

    for nombre, *_ in participantes:
        cuenta(nombre)
    return guardar(ResumenDePartida(codigo, 2, motivo, tuple(Participante(*p) for p in participantes), ronda))


def test_quien_se_va_nunca_gana_lp_aunque_su_salida_lo_deje_a_media_tabla():
    for nombre in ('ana', 'beto', 'carla', 'dario'):
        clasificada(nombre, 7, 40)

    # dario se fue tarde (2.º de 4 por orden de salida), beto y carla antes; queda ana.
    _guardar_con_salidas(
        'SALIDAS', 'ultimo_jugador', 6,
        ('ana', 1, 9, 1, 'activo'),
        ('dario', 2, 6, 0, 'se_rindio'),
        ('carla', 3, 4, 0, 'se_rindio'),
        ('beto', 4, 2, 0, 'se_rindio'),
    )

    for nombre in ('dario', 'carla', 'beto'):
        assert _de(nombre).lp < 40, f'{nombre} se fue y no puede ganar LP'
        assert Participacion.objects.get(nombre=nombre).cambio < 0
    # Todos los que se fueron pierden igual que el último de la tabla.
    assert len({Participacion.objects.get(nombre=n).cambio for n in ('dario', 'carla', 'beto')}) == 1
    assert _de('ana').lp > 40


def test_en_una_anulada_quien_se_va_pierde_como_ultimo_aunque_su_puesto_sea_mejor():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)
    clasificada('carla', 7, 40)

    _guardar_con_salidas(
        'ANUL3', 'ultimo_jugador', 1,
        ('ana', 1, 0, 0, 'activo'),
        ('beto', 2, 0, 0, 'se_rindio'),
        ('carla', 3, 0, 0, 'se_rindio'),
    )

    assert Participacion.objects.get(nombre='beto').cambio == Participacion.objects.get(nombre='carla').cambio < 0
    assert Participacion.objects.get(nombre='ana').cambio == 0


def test_quien_se_fue_no_suma_una_victoria_ni_cuando_se_van_todos_ni_empatados():
    _guardar_con_salidas(
        'TODOS', 'todos_se_fueron', 4,
        ('ana', 1, 0, 0, 'desconectado'),
        ('beto', 1, 0, 0, 'desconectado'),
        ('carla', 3, 0, 0, 'se_rindio'),
    )

    for nombre in ('ana', 'beto', 'carla'):
        assert (_de(nombre).partidas, _de(nombre).victorias) == (1, 0)


def test_con_una_cuenta_borrada_los_lp_siguen_en_su_escala():
    clasificada('ana', 7, 40, mu=25 + (ligas.referencia_de(7) - ligas.MMR_INICIAL) / ligas.MMR_POR_MU)
    clasificada('beto', 7, 40, mu=25 + (ligas.referencia_de(7) - ligas.MMR_INICIAL) / ligas.MMR_POR_MU)
    from clasificacion.guardado import guardar
    from salas.dominio import Participante, ResumenDePartida

    # Eran 3: se borró la del medio. Beto, que quedó 3.º de 3, ahora es el último de 2.
    guardar(ResumenDePartida('BORRADA', 2, 'tablero_lleno', (
        Participante('ana', 1, 9, 1, 'activo'),
        Participante('fantasma', 2, 7, 0, 'activo'),
        Participante('beto', 3, 3, 0, 'activo'),
    )))

    assert Participacion.objects.get(nombre='ana').cambio == 20
    assert Participacion.objects.get(nombre='beto').cambio == -20, 'como último de 2, no de 3'


def test_si_se_borra_la_cuenta_del_primero_el_siguiente_pasa_a_ser_el_primero_y_gana():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)
    from clasificacion.guardado import guardar
    from salas.dominio import Participante, ResumenDePartida

    guardar(ResumenDePartida('PRIMERO', 2, 'tablero_lleno', (
        Participante('fantasma', 1, 20, 3, 'activo'),
        Participante('ana', 2, 9, 1, 'activo'),
        Participante('beto', 3, 3, 0, 'activo'),
    )))

    assert (_de('ana').victorias, _de('beto').victorias) == (1, 0)


def test_con_el_colchon_el_cambio_guardado_es_lo_que_de_verdad_se_perdio():
    clasificada('ana', 7, 5, colchon=2)
    clasificada('beto', 7, 40)

    partida(('beto', 1), ('ana', 2))

    ana = Participacion.objects.get(nombre='ana')
    assert ana.lp_antes == 5 and ana.lp_despues == 0
    assert ana.cambio == -5, 'no los 12 o 20 que le tocaban'
    assert (ana.proteccion, ana.movimiento) == ('colchon', '')


def test_en_bronce_v_el_cambio_guardado_es_lo_que_de_verdad_se_perdio():
    clasificada('ana', 0, 4)
    clasificada('beto', 0, 40)

    partida(('beto', 1), ('ana', 2))

    ana = Participacion.objects.get(nombre='ana')
    assert (ana.cambio, ana.proteccion) == (-4, 'suelo')


def test_la_participacion_anota_si_subio_o_bajo_de_division():
    clasificada('ana', 7, 95, colchon=0)
    clasificada('beto', 7, 2, colchon=0)

    partida(('ana', 1), ('beto', 2))

    ana = Participacion.objects.get(nombre='ana')
    beto = Participacion.objects.get(nombre='beto')
    assert (ana.movimiento, ana.proteccion) == ('sube', '')
    assert (beto.movimiento, beto.proteccion) == ('baja', '')
