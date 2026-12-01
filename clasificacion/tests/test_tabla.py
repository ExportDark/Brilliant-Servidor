"""La tabla por páginas: el orden, los puestos, cuántos hay por liga, mi puesto y la búsqueda."""

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from clasificacion import ligas, tabla
from clasificacion.models import Clasificacion
from clasificacion.presentacion import retadores_de_hoy

from .ayudantes import clasificada, cuenta, partida
from .conftest import cliente_de

pytestmark = pytest.mark.django_db

MAESTRO = ligas.INDICE_DE_MAESTRO


@pytest.fixture(autouse=True)
def _sin_limites():
    cache.clear()
    yield
    cache.clear()


def _tabla(usuario='ana', **parametros):
    cuenta(usuario)
    return cliente_de(usuario).get('/clasificacion/', parametros).data


def _llenar(cuantos: int) -> list[str]:
    """[cuantos] clasificados de Bronce a Oro con LP distintos; devuelve sus nombres de la
    tabla de arriba a abajo."""
    nombres = []
    for i in range(cuantos):
        nombre = f'j{i:03d}'
        clasificada(nombre, i % 15, (i * 7) % 90)
        nombres.append(nombre)
    return [c.usuario.get_username() for c in tabla._en_orden(tabla.clasificados())]


def test_las_paginas_son_seguidas_y_con_el_puesto_de_toda_la_tabla():
    orden = _llenar(23)

    primera = _tabla(desde=0, cuantos=10)['jugadores']
    segunda = _tabla(desde=10, cuantos=10)['jugadores']
    tercera = _tabla(desde=20, cuantos=10)['jugadores']

    assert [f['usuario'] for f in primera + segunda + tercera] == orden
    assert [f['puesto'] for f in primera + segunda + tercera] == list(range(1, 24))


def test_sin_parametros_la_tabla_es_la_de_siempre_hasta_200():
    _llenar(5)

    datos = _tabla()

    assert [f['puesto'] for f in datos['jugadores']] == [1, 2, 3, 4, 5]
    assert {'temporada', 'jugadores', 'en_clasificacion', 'clasificandose'} <= set(datos)
    assert datos['total'] == datos['clasificados'] == 5 and datos['desde'] == 0


def test_los_retador_van_primero_aunque_un_maestro_que_no_juega_tenga_mas_lp():
    clasificada('viejo', MAESTRO, 900)
    Clasificacion.objects.filter(usuario__username='viejo').update(actualizada=timezone.now() - timedelta(days=20))
    for nombre, lp in [('a', 300), ('b', 200), ('c', 150), ('d', 120)]:
        clasificada(nombre, MAESTRO, lp)
    clasificada('z', 24, 80)

    filas = _tabla(desde=0, cuantos=10)['jugadores']

    assert [f['usuario'] for f in filas] == ['a', 'b', 'c', 'viejo', 'd', 'z']
    assert [f['puesto'] for f in filas] == [1, 2, 3, 4, 5, 6]
    assert [f['rango']['liga'] for f in filas] == ['retador'] * 3 + ['maestro'] * 2 + ['diamante']
    # Una página que empieza en medio de los Retador sigue con los puestos correctos.
    corte = _tabla(desde=2, cuantos=3)['jugadores']
    assert [(f['usuario'], f['puesto']) for f in corte] == [('c', 3), ('viejo', 4), ('d', 5)]


def test_mi_puesto_es_el_de_la_tabla_completa_para_un_retador_un_maestro_y_uno_de_abajo():
    clasificada('viejo', MAESTRO, 900)
    Clasificacion.objects.filter(usuario__username='viejo').update(actualizada=timezone.now() - timedelta(days=20))
    for nombre, lp in [('a', 300), ('b', 200), ('c', 150), ('d', 120)]:
        clasificada(nombre, MAESTRO, lp)
    _llenar(40)
    completa = [f['usuario'] for f in _tabla(cuantos=200)['jugadores']]
    retadores = retadores_de_hoy()

    for usuario in ('a', 'c', 'viejo', 'd', 'j000', 'j020', completa[-1]):
        c = Clasificacion.objects.get(usuario__username=usuario)
        assert tabla.puesto_de(c, retadores) == completa.index(usuario) + 1, usuario
        assert _tabla(usuario)['yo']['puesto'] == completa.index(usuario) + 1


def test_yo_tiene_el_puesto_aunque_no_salga_en_la_pagina_que_se_pidio():
    _llenar(30)
    ultimo = tabla._en_orden(tabla.clasificados()).last().usuario.get_username()

    datos = _tabla(ultimo, desde=0, cuantos=5)

    assert ultimo not in [f['usuario'] for f in datos['jugadores']]
    assert datos['yo']['puesto'] == 30
    assert datos['yo']['fila']['usuario'] == ultimo and datos['yo']['fila']['puesto'] == 30
    assert datos['yo']['rango']['clasificado'] is True


def test_yo_en_clasificacion_dice_cuantas_lleva_y_no_tiene_puesto():
    partida(('ana', 1), ('beto', 2))
    partida(('ana', 1), ('beto', 2))

    yo = _tabla('ana')['yo']

    assert yo['puesto'] is None and yo['fila'] is None
    assert yo['rango']['clasificado'] is False and yo['rango']['jugadas_de_clasificacion'] == 2


def test_yo_sin_partidas_no_tiene_nada():
    yo = _tabla('nueva')['yo']

    assert yo['puesto'] is None and yo['rango']['jugadas_de_clasificacion'] == 0


def test_cuantos_hay_en_cada_liga_sale_de_toda_la_tabla_no_de_las_200_primeras():
    for i in range(3):
        clasificada(f'br{i}', 2)
    for i in range(2):
        clasificada(f'or{i}', 10)
    clasificada('di', 22)
    for nombre, lp in [('m1', 300), ('m2', 200), ('m3', 150), ('m4', 50)]:
        clasificada(nombre, MAESTRO, lp)

    datos = _tabla()

    assert datos['ligas'] == {
        'retador': 3, 'maestro': 1, 'diamante': 1, 'platino': 0, 'oro': 2, 'plata': 0, 'bronce': 3,
    }
    assert datos['clasificados'] == 10


def test_el_filtro_por_liga_da_solo_esa_liga_con_el_puesto_de_toda_la_tabla():
    clasificada('m1', MAESTRO, 300)
    clasificada('m2', MAESTRO, 50)
    clasificada('d1', 22, 10)
    for i, lp in enumerate([80, 60, 40]):
        clasificada(f'o{i}', 10, lp)
    clasificada('b1', 1)

    oro = _tabla(liga='oro')
    maestro = _tabla(liga='maestro')
    retador = _tabla(liga='retador')

    assert [(f['usuario'], f['puesto']) for f in oro['jugadores']] == [('o0', 4), ('o1', 5), ('o2', 6)]
    assert oro['total'] == 3
    # Los dos de Maestro son Retador (m2 no llega a 100 LP: no lo es).
    assert [(f['usuario'], f['puesto']) for f in maestro['jugadores']] == [('m2', 2)]
    assert [(f['usuario'], f['puesto']) for f in retador['jugadores']] == [('m1', 1)]
    segunda = _tabla(liga='oro', desde=1, cuantos=1)
    assert [(f['usuario'], f['puesto']) for f in segunda['jugadores']] == [('o1', 5)]


def test_con_clasificandose_los_que_juegan_su_clasificacion_van_al_final_sin_puesto():
    clasificada('ana', 12, 40)
    partida(('beto', 1), ('carla', 2))
    partida(('beto', 1), ('carla', 2))
    partida(('dani', 1), ('carla', 2))

    datos = _tabla(con_clasificandose=1, desde=0, cuantos=10)

    assert [(f['usuario'], f['puesto']) for f in datos['jugadores']] == [
        ('ana', 1), ('carla', None), ('beto', None), ('dani', None),
    ]
    assert datos['jugadores'][1]['rango']['jugadas_de_clasificacion'] == 3
    assert datos['total'] == 4 and datos['clasificandose'] == []
    # Una página que empieza después de los clasificados.
    resto = _tabla(con_clasificandose=1, desde=2, cuantos=10)['jugadores']
    assert [f['usuario'] for f in resto] == ['beto', 'dani']


def test_en_clasificacion_no_cuenta_a_quien_todavia_no_jugo_esta_temporada():
    clasificada('ana', 12, 40)
    partida(('beto', 1), ('carla', 2))
    Clasificacion.objects.filter(usuario__username='ana').update(jugadas_de_clasificacion=0, partidas=0)
    cuenta('dani')
    Clasificacion.objects.create(usuario=cuenta('dani'), jugadas_de_clasificacion=0)

    datos = _tabla()

    assert datos['en_clasificacion'] == 2
    assert sorted(c['usuario'] for c in datos['clasificandose']) == ['beto', 'carla']
    assert datos['clasificados'] == 0


def test_la_liga_en_clasificacion_da_a_los_que_estan_jugando_su_clasificacion():
    partida(('beto', 1), ('carla', 2))

    datos = _tabla(liga='en_clasificacion')

    assert sorted(f['usuario'] for f in datos['jugadores']) == ['beto', 'carla']
    assert all(f['puesto'] is None for f in datos['jugadores']) and datos['total'] == 2


def test_buscar_no_distingue_mayusculas_da_el_puesto_real_e_incluye_a_los_de_clasificacion():
    clasificada('Ana', 12, 40)
    clasificada('banana', 3, 10)
    clasificada('beto', 14, 10)
    partida(('analia', 1), ('carla', 2))

    datos = _tabla('beto', buscar='ANA')

    assert [(f['usuario'], f['puesto']) for f in datos['jugadores']] == [('Ana', 2), ('banana', 3)]
    assert [c['usuario'] for c in datos['clasificandose']] == ['analia']
    assert datos['clasificandose'][0]['jugadas_de_clasificacion'] == 1


def test_buscar_lee_los_retador_una_sola_vez_y_cuesta_una_consulta_por_resultado():
    for i in range(25):
        clasificada(f'zz{i:02d}', i % 15, i)
    for i in range(5):
        clasificada(f'yy{i:02d}', i % 15, i)
    cliente = cliente_de('beto')

    def consultas(texto):
        with CaptureQueriesContext(connection) as capturadas:
            assert len(cliente.get('/clasificacion/', {'buscar': texto}).data['jugadores']) > 0
        return len(capturadas)

    pocas, muchas = consultas('yy'), consultas('zz')

    # 20 resultados más: a lo sumo una consulta más por cada uno (su puesto), no dos.
    assert muchas - pocas <= 20


def test_una_consulta_mala_da_400():
    cliente = cliente_de('ana')

    for parametros in [{'desde': 'x'}, {'desde': '-1'}, {'cuantos': '0'}, {'cuantos': '500'}]:
        respuesta = cliente.get('/clasificacion/', parametros)
        assert (respuesta.status_code, respuesta.data['codigo']) == (400, 'consulta_invalida'), parametros
    respuesta = cliente.get('/clasificacion/', {'liga': 'cobre'})
    assert (respuesta.status_code, respuesta.data['codigo']) == (400, 'liga_desconocida')


def test_buscar_tiene_su_propio_limite_y_listar_no():
    cliente = cliente_de('ana')
    for _ in range(60):
        assert cliente.get('/clasificacion/', {'buscar': 'x'}).status_code == 200

    assert cliente.get('/clasificacion/', {'buscar': 'x'}).status_code == 429
    assert cliente.get('/clasificacion/').status_code == 200


def test_yo_trae_el_puesto_y_cuantos_hay():
    clasificada('ana', 12, 40)
    clasificada('beto', 14, 10)

    datos = cliente_de('ana').get('/clasificacion/yo/').data

    assert datos['puesto'] == 2 and datos['clasificados'] == 2
