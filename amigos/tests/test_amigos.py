"""Los amigos: pedir, aceptar, rechazar, quitar, y lo que ve cada uno de sus amigos."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from knox.models import AuthToken

from amigos.models import Amistad
from amigos.servicio import MAXIMO_DE_AMIGOS, MAXIMO_DE_ENVIADAS
from clasificacion.tests.ayudantes import clasificada

from .conftest import amigos, cliente_de

pytestmark = pytest.mark.django_db


def _pedir(cliente, nombre):
    return cliente.post('/amigos/solicitudes/', {'usuario': nombre}, format='json')


def test_todo_pide_sesion():
    from rest_framework.test import APIClient

    anonimo = APIClient()
    assert anonimo.get('/amigos/').status_code == 401
    assert anonimo.get('/amigos/avisos/').status_code == 401
    assert anonimo.post('/amigos/solicitudes/', {'usuario': 'x'}, format='json').status_code == 401
    assert anonimo.post('/amigos/ana/invitar/', {'codigo': 'X'}, format='json').status_code == 401


def test_sin_nada_las_listas_estan_vacias():
    assert cliente_de('ana').get('/amigos/').data == {'amigos': [], 'recibidas': [], 'enviadas': []}


def test_una_solicitud_aparece_enviada_para_quien_la_manda_y_recibida_para_el_otro():
    ana, beto = cliente_de('ana'), cliente_de('beto')

    respuesta = _pedir(ana, 'beto')

    assert respuesta.status_code == 200 and respuesta.data['enviadas'] == ['beto']
    assert beto.get('/amigos/').data['recibidas'] == ['ana']
    assert ana.get('/amigos/').data['amigos'] == [] and beto.get('/amigos/').data['amigos'] == []


def test_al_aceptar_son_amigos_los_dos():
    ana, beto = amigos('ana', 'beto')

    assert [f['usuario'] for f in ana.get('/amigos/').data['amigos']] == ['beto']
    assert [f['usuario'] for f in beto.get('/amigos/').data['amigos']] == ['ana']
    assert ana.get('/amigos/').data['enviadas'] == []


def test_el_nombre_se_busca_sin_distinguir_mayusculas():
    cliente_de('Beto')

    assert _pedir(cliente_de('ana'), 'bETO').status_code == 200


def test_si_los_dos_se_piden_quedan_como_amigos_en_el_acto():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    _pedir(ana, 'beto')

    respuesta = _pedir(beto, 'ana')

    assert [f['usuario'] for f in respuesta.data['amigos']] == ['ana']
    assert Amistad.objects.count() == 1


@pytest.mark.parametrize(
    ('nombre', 'estado', 'codigo'),
    [
        ('nadie', 404, 'jugador_no_encontrado'),
        ('', 400, 'jugador_no_encontrado'),
        (None, 400, 'jugador_no_encontrado'),
        ('ana', 400, 'a_ti_mismo'),
    ],
)
def test_pedir_a_quien_no_existe_o_a_uno_mismo(nombre, estado, codigo):
    respuesta = _pedir(cliente_de('ana'), nombre)

    assert (respuesta.status_code, respuesta.data['codigo']) == (estado, codigo)


def test_no_se_puede_pedir_dos_veces_ni_a_un_amigo():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    _pedir(ana, 'beto')
    assert _pedir(ana, 'beto').data['codigo'] == 'ya_enviada'

    beto.post('/amigos/solicitudes/ana/aceptar/', format='json')
    for cliente, otro in ((ana, 'beto'), (beto, 'ana')):
        respuesta = _pedir(cliente, otro)
        assert (respuesta.status_code, respuesta.data['codigo']) == (409, 'ya_son_amigos')


def test_rechazar_borra_la_solicitud_y_se_puede_volver_a_pedir():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    _pedir(ana, 'beto')

    respuesta = beto.post('/amigos/solicitudes/ana/rechazar/', format='json')

    assert respuesta.data['recibidas'] == []
    assert ana.get('/amigos/').data['enviadas'] == []
    assert _pedir(ana, 'beto').status_code == 200


def test_solo_quien_recibe_puede_aceptar_o_rechazar():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    _pedir(ana, 'beto')

    for ruta in ('aceptar', 'rechazar'):
        respuesta = ana.post(f'/amigos/solicitudes/beto/{ruta}/', format='json')
        assert (respuesta.status_code, respuesta.data['codigo']) == (404, 'sin_solicitud')
    assert beto.get('/amigos/').data['recibidas'] == ['ana']


def test_quitar_a_un_amigo_lo_quita_de_los_dos():
    ana, beto = amigos('ana', 'beto')

    ana.delete('/amigos/quitar/beto/')

    assert ana.get('/amigos/').data['amigos'] == [] and beto.get('/amigos/').data['amigos'] == []


def test_quitar_cancela_la_solicitud_que_mandaste_pero_no_la_que_te_mandaron():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    _pedir(ana, 'beto')

    assert beto.delete('/amigos/quitar/ana/').status_code == 404
    assert ana.delete('/amigos/quitar/beto/').data['enviadas'] == []


def test_quitar_a_quien_no_es_amigo_es_un_404():
    cliente_de('beto')

    respuesta = cliente_de('ana').delete('/amigos/quitar/beto/')

    assert (respuesta.status_code, respuesta.data['codigo']) == (404, 'no_son_amigos')


def test_el_tope_de_amigos_y_el_de_solicitudes_sin_respuesta():
    ana = cliente_de('ana')
    cuenta = get_user_model().objects.get(username='ana')
    for i in range(MAXIMO_DE_ENVIADAS):
        otro = get_user_model().objects.create(username=f'p{i}')
        Amistad.objects.create(de=cuenta, para=otro)
    cliente_de('zeta')

    assert _pedir(ana, 'zeta').data['codigo'] == 'demasiadas_solicitudes'

    Amistad.objects.all().delete()
    for i in range(MAXIMO_DE_AMIGOS):
        otro = get_user_model().objects.create(username=f'q{i}')
        Amistad.objects.create(de=cuenta, para=otro, aceptada=True)
    assert _pedir(ana, 'zeta').data['codigo'] == 'demasiados_amigos'


def test_borrar_una_cuenta_borra_sus_amistades():
    amigos('ana', 'beto')

    get_user_model().objects.get(username='beto').delete()

    assert Amistad.objects.count() == 0
    assert cliente_de('ana').get('/amigos/').data['amigos'] == []


def test_adivinar_nombres_tiene_su_limite_por_hora():
    ana = cliente_de('ana')
    for i in range(30):
        assert _pedir(ana, f'nadie{i}').status_code == 404

    assert _pedir(ana, 'nadie_mas').status_code == 429


# ---------------------------------------------------------------- lo que ven de sus amigos


def test_el_amigo_trae_su_rango_y_uno_sin_partidas_no_tiene():
    ana, _ = amigos('ana', 'beto')
    clasificada('beto', 13, 45)
    amigos('ana', 'carla')

    filas = {f['usuario']: f for f in ana.get('/amigos/').data['amigos']}

    assert filas['beto']['rango']['nombre'] == 'Oro II' and filas['beto']['rango']['lp'] == 45
    assert filas['carla']['rango']['clasificado'] is False


def _usar_sesion(usuario, hace):
    """La sesión de [usuario] se usó por última vez hace [hace]: con AUTO_REFRESH, vence
    TOKEN_TTL después de su último uso."""
    from knox.settings import knox_settings

    AuthToken.objects.filter(user__username=usuario).update(
        expiry=timezone.now() + knox_settings.TOKEN_TTL - hace,
    )


def test_en_linea_si_uso_la_sesion_hace_poco_y_desconectado_si_no():
    ana, _ = amigos('ana', 'beto')
    amigos('ana', 'carla')
    _usar_sesion('beto', timedelta(seconds=30))
    _usar_sesion('carla', timedelta(minutes=10))

    estados = {f['usuario']: f['estado'] for f in ana.get('/amigos/').data['amigos']}

    assert estados == {'beto': 'en_linea', 'carla': 'desconectado'}


def test_buscando_partida_o_jugando_se_ve_antes_que_en_linea(salas, reloj):
    from salas.tests.ayudantes import armar_sala

    ana, _ = amigos('ana', 'beto')
    amigos('ana', 'carla')
    amigos('ana', 'dani')
    amigos('ana', 'eli')
    for u in ('beto', 'carla', 'dani', 'eli'):
        _usar_sesion(u, timedelta(seconds=10))
    salas.cola.entrar('beto', 1000)
    codigo = armar_sala(salas, ['carla', 'fer'])  # carla en un lobby
    jugando = armar_sala(salas, ['dani', 'gus'])
    salas.empezar(jugando, 'dani')

    filas = ana.get('/amigos/').data['amigos']

    assert [(f['usuario'], f['estado']) for f in filas] == [
        ('dani', 'jugando'), ('beto', 'buscando'), ('carla', 'en_sala'), ('eli', 'en_linea'),
    ]
    assert codigo


def test_quien_se_fue_de_una_partida_ya_no_aparece_jugando(salas):
    from salas.tests.ayudantes import empezar_preparacion

    ana, _ = amigos('ana', 'beto')
    codigo = empezar_preparacion(salas, ['beto', 'carla'])
    salas.rendirse(codigo, 'beto')

    assert ana.get('/amigos/').data['amigos'][0]['estado'] != 'jugando'


def test_las_solicitudes_pendientes_no_ven_el_estado_de_nadie():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    _pedir(ana, 'beto')

    # Solo los amigos se ven: quien manda una solicitud no ve nada de quien la recibe.
    assert ana.get('/amigos/').data['amigos'] == []
    assert beto.get('/amigos/').data['amigos'] == []


def test_estado_de_no_toca_a_quienes_no_se_pidieron(salas):
    from salas.tests.ayudantes import armar_sala

    armar_sala(salas, ['ana', 'beto'])

    assert salas.estado_de(['ana']) == {'ana': 'en_sala'}
    assert salas.estado_de([]) == {}
