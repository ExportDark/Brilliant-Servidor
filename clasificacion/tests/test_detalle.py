"""El detalle de una partida y el historial por páginas."""

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from clasificacion.models import Participacion

from .ayudantes import clasificada, jugar_hasta_la_ronda_1, partida
from .conftest import cliente_de

pytestmark = pytest.mark.django_db


def test_sin_sesion_no_hay_detalle_ni_historial():
    anonimo = APIClient()

    assert anonimo.get('/clasificacion/detalle/1/').status_code == 401
    assert anonimo.get('/clasificacion/jugadores/ana/partidas/').status_code == 401


def test_el_detalle_trae_a_todos_los_que_jugaron_con_su_cambio_de_lp():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)
    clasificada('carla', 7, 40)
    guardada = partida(('ana', 1), ('beto', 2), ('carla', 3))

    datos = cliente_de('dani').get(f'/clasificacion/detalle/{guardada.id}/').data

    assert datos['id'] == guardada.id and datos['codigo'] == guardada.codigo
    assert (datos['jugadores'], datos['anulada'], datos['temporada']) == (3, False, 1)
    assert [p['usuario'] for p in datos['participantes']] == ['ana', 'beto', 'carla']
    assert [p['puesto'] for p in datos['participantes']] == [1, 2, 3]
    ana, _, carla = datos['participantes']
    assert ana['cambio'] > 0 and carla['cambio'] < 0
    assert ana['rango_antes']['nombre'] == 'Plata III' and ana['rango_antes']['lp'] == 40
    assert ana['rango_despues']['lp'] == 40 + ana['cambio']
    assert {'puntos', 'primeros', 'estado', 'proteccion', 'movimiento'} <= set(ana)


def test_el_detalle_nunca_trae_el_rating_oculto_ni_los_tableros():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)
    guardada = partida(('ana', 1), ('beto', 2))

    datos = cliente_de('ana').get(f'/clasificacion/detalle/{guardada.id}/').data

    texto = str(datos)
    for prohibido in ('mu', 'sigma', 'mmr', 'tablero', 'valores'):
        assert prohibido not in {clave for p in datos['participantes'] for clave in p} | set(datos), prohibido
    assert 'sigma' not in texto and 'mmr' not in texto.lower()


def test_una_cuenta_borrada_sale_sin_nombre():
    guardada = partida(('ana', 1), ('beto', 2))
    get_user_model().objects.get(username='beto').delete()

    datos = cliente_de('ana').get(f'/clasificacion/detalle/{guardada.id}/').data

    assert [p['usuario'] for p in datos['participantes']] == ['ana', None]
    assert 'beto' not in str(datos)


def test_una_partida_que_no_existe_da_404():
    respuesta = cliente_de('ana').get('/clasificacion/detalle/99999/')

    assert (respuesta.status_code, respuesta.data['codigo']) == (404, 'partida_no_encontrada')


def test_una_partida_anulada_dice_que_esta_anulada():
    guardada = partida(('ana', 1), ('beto', 2))
    guardada.anulada = True
    guardada.save()

    assert cliente_de('ana').get(f'/clasificacion/detalle/{guardada.id}/').data['anulada'] is True


def test_mi_partida_por_codigo_trae_tambien_a_los_demas_y_su_id(salas):
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])
    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    datos = clientes['ana'].get(f'/clasificacion/partidas/{codigo}/').data

    assert datos['id'] and [p['usuario'] for p in datos['participantes']] == ['ana', 'beto']
    assert clientes['ana'].get(f"/clasificacion/detalle/{datos['id']}/").data['participantes'] == datos['participantes']


def test_el_historial_por_paginas_trae_el_total_y_las_mas_nuevas_primero():
    for _ in range(25):
        partida(('ana', 1), ('beto', 2))
    cliente = cliente_de('beto')

    primera = cliente.get('/clasificacion/jugadores/ana/partidas/', {'desde': 0, 'cuantos': 10}).data
    ultima = cliente.get('/clasificacion/jugadores/ana/partidas/', {'desde': 20, 'cuantos': 10}).data
    todas = Participacion.objects.filter(usuario__username='ana').order_by('-partida__terminada', '-id')

    assert primera['total'] == 25 and len(primera['partidas']) == 10
    assert len(ultima['partidas']) == 5 and ultima['desde'] == 20
    assert [p['id'] for p in primera['partidas']] == [t.partida_id for t in todas[:10]]
    assert ultima['partidas'][-1]['id'] == todas.last().partida_id


def test_el_historial_de_alguien_que_no_existe_da_404_y_una_consulta_mala_da_400():
    cliente = cliente_de('ana')

    assert cliente.get('/clasificacion/jugadores/nadie/partidas/').status_code == 404
    respuesta = cliente.get('/clasificacion/jugadores/ana/partidas/', {'cuantos': '0'})
    assert (respuesta.status_code, respuesta.data['codigo']) == (400, 'consulta_invalida')


def test_el_perfil_sigue_trayendo_las_20_ultimas_con_su_id():
    for _ in range(22):
        partida(('ana', 1), ('beto', 2))

    datos = cliente_de('beto').get('/clasificacion/jugadores/ana/').data

    assert len(datos['partidas_recientes']) == 20 and datos['partidas_recientes'][0]['id']
