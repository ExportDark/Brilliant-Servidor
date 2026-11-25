"""La API de la clasificación: la tabla, mi rango, el perfil y la partida por código."""

import pytest
from rest_framework.test import APIClient

from clasificacion import ligas

from .ayudantes import clasificada, cuenta, jugar_hasta_la_ronda_1, partida
from .conftest import cliente_de

pytestmark = pytest.mark.django_db


def test_sin_sesion_ninguna_ruta_funciona():
    anonimo = APIClient()

    for ruta in ['/clasificacion/', '/clasificacion/yo/', '/clasificacion/jugadores/ana/', '/clasificacion/partidas/ABC234/']:
        assert anonimo.get(ruta).status_code == 401, ruta


def test_la_tabla_va_del_rango_mas_alto_al_mas_bajo_con_los_lp_como_desempate():
    clasificada('ana', 12, 40)  # Oro III
    clasificada('beto', 12, 70)  # Oro III, más LP
    clasificada('carla', 20, 0)  # Platino... Diamante V
    clasificada('dani', 3, 10)  # Bronce II

    datos = cliente_de('ana').get('/clasificacion/').data

    assert [f['usuario'] for f in datos['jugadores']] == ['carla', 'beto', 'ana', 'dani']
    assert [f['puesto'] for f in datos['jugadores']] == [1, 2, 3, 4]
    primera = datos['jugadores'][0]
    assert primera['rango'] == {
        'clasificado': True, 'jugadas_de_clasificacion': 5, 'de_clasificacion': 5,
        'liga': 'diamante', 'division': 5, 'lp': 0, 'nombre': 'Diamante V',
    }
    assert {'partidas', 'victorias', 'porcentaje_de_victorias'} <= set(primera)


def test_la_tabla_no_incluye_a_los_que_siguen_en_clasificacion_pero_los_cuenta_aparte():
    clasificada('ana', 12, 40)
    partida(('beto', 1), ('carla', 2))  # una partida: siguen en clasificación

    datos = cliente_de('ana').get('/clasificacion/').data

    assert [f['usuario'] for f in datos['jugadores']] == ['ana']
    assert datos['en_clasificacion'] == 2


def test_los_tres_de_maestro_con_mas_lp_son_retador_y_van_primero():
    base = ligas.INDICE_DE_MAESTRO
    for usuario, lp in [('a', 340), ('b', 120), ('c', 100), ('d', 99), ('e', 500)]:
        clasificada(usuario, base, lp)
    clasificada('f', 24, 80)  # Diamante I

    filas = cliente_de('a').get('/clasificacion/').data['jugadores']

    assert [f['usuario'] for f in filas] == ['e', 'a', 'b', 'c', 'd', 'f']
    assert [f['rango']['liga'] for f in filas] == ['retador', 'retador', 'retador', 'maestro', 'maestro', 'diamante']
    assert filas[0]['rango']['nombre'] == 'Retador' and filas[3]['rango']['nombre'] == 'Maestro'


def test_mi_rango_dice_en_que_liga_estoy_o_cuantas_de_clasificacion_llevo():
    ana = cliente_de('ana')
    nueva = ana.get('/clasificacion/yo/').data
    assert nueva['usuario'] == 'ana'
    assert nueva['rango']['clasificado'] is False and nueva['rango']['jugadas_de_clasificacion'] == 0

    partida(('ana', 1), ('beto', 2))
    assert ana.get('/clasificacion/yo/').data['rango']['jugadas_de_clasificacion'] == 1

    clasificada('ana', 13, 45)
    yo = ana.get('/clasificacion/yo/').data
    assert yo['rango']['nombre'] == 'Oro II' and yo['rango']['lp'] == 45


def test_el_perfil_trae_el_rango_las_estadisticas_la_mejor_liga_y_las_ultimas_partidas():
    clasificada('beto', 13, 45, mejor_indice=15)
    partida(('beto', 1), ('ana', 2))
    partida(('ana', 1), ('beto', 2))

    datos = cliente_de('ana').get('/clasificacion/jugadores/beto/').data

    assert datos['usuario'] == 'beto'
    assert datos['rango']['nombre'] is not None
    assert datos['mejor_liga'] == 'Platino V'
    assert (datos['partidas'], datos['victorias'], datos['porcentaje_de_victorias']) == (2, 1, 50)
    recientes = datos['partidas_recientes']
    assert [r['puesto'] for r in recientes] == [2, 1], 'la más nueva primero'
    assert {'codigo', 'terminada', 'nivel', 'jugadores', 'puntos', 'cambio', 'rango_antes', 'rango_despues'} <= set(recientes[0])


def test_el_perfil_no_distingue_mayusculas_y_un_nombre_que_no_existe_da_404():
    partida(('Beto', 1), ('ana', 2))
    ana = cliente_de('ana')

    assert ana.get('/clasificacion/jugadores/beto/').data['usuario'] == 'Beto'
    respuesta = ana.get('/clasificacion/jugadores/nadie/')
    assert respuesta.status_code == 404
    assert respuesta.data['codigo'] == 'jugador_no_encontrado'


def test_el_perfil_de_alguien_que_nunca_jugo_existe_y_esta_vacio():
    cuenta('beto')

    datos = cliente_de('ana').get('/clasificacion/jugadores/beto/').data

    assert datos['rango']['clasificado'] is False
    assert (datos['partidas'], datos['mejor_liga'], datos['partidas_recientes']) == (0, None, [])


def test_el_historial_trae_las_ultimas_20_y_un_jugador_borrado_se_ve_como_cuenta_borrada():
    for _ in range(25):
        partida(('ana', 1), ('beto', 2))

    datos = cliente_de('beto').get('/clasificacion/jugadores/ana/').data

    assert len(datos['partidas_recientes']) == 20


def test_la_partida_por_codigo_no_esta_hasta_que_termina_y_despues_dice_como_me_fue(salas):
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])
    assert clientes['ana'].get(f'/clasificacion/partidas/{codigo}/').status_code == 404

    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    ana = clientes['ana'].get(f'/clasificacion/partidas/{codigo}/')
    beto = clientes['beto'].get(f'/clasificacion/partidas/{codigo.lower()}/')
    assert ana.status_code == 200 and ana.data['puesto'] == 1 and ana.data['codigo'] == codigo
    assert beto.data['puesto'] == 2 and beto.data['estado'] == 'se_rindio'
    # Es la primera de clasificación: todavía no hay rango ni cambio de LP.
    assert ana.data['cambio'] is None and ana.data['rango_despues'] is None


def test_la_partida_por_codigo_trae_el_cambio_de_lp_de_quien_ya_esta_clasificado(salas):
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])
    salas._salas[codigo].ronda = 3  # pasó la ronda 3: la partida cuenta
    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    datos = clientes['ana'].get(f'/clasificacion/partidas/{codigo}/').data

    assert datos['cambio'] > 0 and datos['anulada'] is False
    assert datos['rango_antes']['nombre'] == 'Plata III' and datos['rango_antes']['lp'] == 40
    assert datos['rango_despues']['lp'] == 40 + datos['cambio']
    # Sube la tabla y se ve en el perfil.
    filas = clientes['ana'].get('/clasificacion/').data['jugadores']
    assert filas[0]['usuario'] == 'ana'


def test_la_partida_de_otro_codigo_o_de_otra_cuenta_no_aparece():
    partida(('ana', 1), ('beto', 2))
    from clasificacion.models import PartidaClasificatoria

    codigo = PartidaClasificatoria.objects.get().codigo
    cuenta('carla')

    assert cliente_de('carla').get(f'/clasificacion/partidas/{codigo}/').status_code == 404
    assert cliente_de('ana').get('/clasificacion/partidas/ZZZZZZ/').status_code == 404
