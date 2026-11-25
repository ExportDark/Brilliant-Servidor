"""La cola por la API HTTP, como la usa la app: buscar, preguntar, aceptar, y la sala que sale."""

import pytest

from clasificacion.tests.ayudantes import clasificada
from clasificacion.tests.conftest import cliente_de
from salas import cola as c
from salas import registro as modulo_registro

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _registro_de_prueba(salas, monkeypatch):
    """Cada test usa un registro con reloj y dados falsos, vacío."""
    monkeypatch.setattr(modulo_registro, 'registro', salas)


def test_todo_pide_sesion():
    from rest_framework.test import APIClient

    anonimo = APIClient()
    for ruta in ('/cola/', '/cola/aceptar/', '/cola/rechazar/', '/cola/salir/'):
        assert anonimo.post(ruta).status_code == 401
    assert anonimo.get('/cola/').status_code == 401


def test_sin_buscar_el_estado_es_fuera():
    datos = cliente_de('ana').get('/cola/').data

    assert datos == {'estado': 'fuera', 'buscando': 0, 'motivo': None}


def test_buscar_y_preguntar_cuenta_la_espera(reloj):
    ana = cliente_de('ana')

    assert ana.post('/cola/').data['estado'] == 'buscando'
    reloj.avanzar(4)

    datos = ana.get('/cola/').data
    assert (datos['estado'], datos['segundos'], datos['buscando']) == ('buscando', 4, 1)


def test_dos_cuentas_buscan_aceptan_y_las_dos_ven_la_misma_sala(reloj):
    ana, beto = cliente_de('ana'), cliente_de('beto')
    ana.post('/cola/')
    beto.post('/cola/')
    for _ in range(c.SEGUNDOS_PARA_BAJAR_A_2 + 1):
        reloj.avanzar(1)
        ana.get('/cola/')
        beto.get('/cola/')

    propuesta = ana.get('/cola/').data
    assert (propuesta['estado'], propuesta['jugadores']) == ('propuesta', 2)
    assert 'usuarios' not in propuesta and 'ana' not in str(propuesta) and 'beto' not in str(propuesta)

    assert ana.post('/cola/aceptar/').data['acepte'] is True
    assert beto.post('/cola/aceptar/').data['estado'] == 'lista'
    codigo = ana.get('/cola/').data['codigo']
    assert beto.get('/cola/').data['codigo'] == codigo

    sala = ana.get(f'/salas/{codigo}/').data
    assert sala['estado'] == 'preparando'
    assert sorted(j['usuario'] for j in sala['jugadores']) == ['ana', 'beto']
    assert beto.get(f'/salas/{codigo}/').status_code == 200


def test_rechazar_y_salir_responden_el_estado(reloj):
    ana, beto = cliente_de('ana'), cliente_de('beto')
    ana.post('/cola/')
    beto.post('/cola/')
    for _ in range(c.SEGUNDOS_PARA_BAJAR_A_2 + 1):
        reloj.avanzar(1)
        ana.get('/cola/')
        beto.get('/cola/')

    assert beto.post('/cola/rechazar/').data == {'estado': 'fuera', 'buscando': 1, 'motivo': 'rechazaste'}
    assert ana.post('/cola/salir/').data['estado'] == 'fuera'


def test_aceptar_sin_partida_es_un_409_con_su_codigo():
    respuesta = cliente_de('ana').post('/cola/aceptar/')

    assert respuesta.status_code == 409
    assert respuesta.data['codigo'] == 'sin_partida_encontrada'


def test_buscar_dentro_de_una_sala_es_un_409():
    ana = cliente_de('ana')
    ana.post('/salas/')

    respuesta = ana.post('/cola/')

    assert (respuesta.status_code, respuesta.data['codigo']) == (409, 'ya_estas_en_una_sala')


def test_el_mmr_de_la_cuenta_decide_con_quien_se_junta(reloj):
    clasificada('ana', 3)
    clasificada('beto', 22)
    ana, beto, carla = cliente_de('ana'), cliente_de('beto'), cliente_de('carla')
    for cliente in (ana, beto, carla):
        cliente.post('/cola/')
    for _ in range(c.SEGUNDOS_PARA_BAJAR_A_2 + 1):
        reloj.avanzar(1)
        for cliente in (ana, beto, carla):
            cliente.get('/cola/')

    # ana (Bronce) y carla (cuenta nueva, 1000) están cerca; beto (Diamante) está lejos.
    assert ana.get('/cola/').data['estado'] == 'propuesta'
    assert carla.get('/cola/').data['estado'] == 'propuesta'
    assert beto.get('/cola/').data['estado'] == 'buscando'


def test_una_partida_armada_por_la_cola_si_cuenta_para_la_clasificacion(reloj):
    from clasificacion.models import PartidaClasificatoria
    from clasificacion.tests.ayudantes import jugar_hasta_la_ronda_1

    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])
    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    assert PartidaClasificatoria.objects.filter(codigo=codigo).count() == 1


def test_una_partida_de_sala_con_codigo_es_amistosa_y_no_queda_registrada():
    from clasificacion.models import PartidaClasificatoria
    from clasificacion.tests.ayudantes import jugar_hasta_la_ronda_1

    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'], emparejada=False)
    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    assert clientes['ana'].get(f'/salas/{codigo}/').data['estado'] == 'terminada'
    assert PartidaClasificatoria.objects.count() == 0
    assert clientes['ana'].get(f'/clasificacion/partidas/{codigo}/').status_code == 404
