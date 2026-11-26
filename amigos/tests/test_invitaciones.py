"""Invitar a un amigo a mi sala: solo desde el lobby de una sala con código, solo a un amigo, y
la invitación dura poco."""

import pytest

from amigos.invitaciones import SEGUNDOS_DE_INVITACION
from salas.tests.ayudantes import armar_sala

from .conftest import amigos, cliente_de

pytestmark = pytest.mark.django_db


def _invitar(cliente, a, codigo):
    return cliente.post(f'/amigos/{a}/invitar/', {'codigo': codigo}, format='json')


def test_sin_nada_no_hay_avisos():
    assert cliente_de('ana').get('/amigos/avisos/').data == {'invitaciones': [], 'solicitudes': 0}


def test_las_solicitudes_pendientes_se_cuentan_en_los_avisos():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    ana.post('/amigos/solicitudes/', {'usuario': 'beto'}, format='json')

    assert beto.get('/amigos/avisos/').data['solicitudes'] == 1
    assert ana.get('/amigos/avisos/').data['solicitudes'] == 0


def test_un_amigo_recibe_la_invitacion_a_la_sala_del_lobby():
    ana, beto = amigos('ana', 'beto')
    codigo = ana.post('/salas/', format='json').data['codigo']

    assert _invitar(ana, 'beto', codigo).status_code == 204

    assert beto.get('/amigos/avisos/').data['invitaciones'] == [{'de': 'ana', 'codigo': codigo}]
    assert ana.get('/amigos/avisos/').data['invitaciones'] == []


def test_el_codigo_se_acepta_en_minusculas():
    ana, beto = amigos('ana', 'beto')
    codigo = ana.post('/salas/', format='json').data['codigo']

    assert _invitar(ana, 'beto', codigo.lower()).status_code == 204


def test_solo_se_invita_a_un_amigo():
    ana, beto = cliente_de('ana'), cliente_de('beto')
    codigo = ana.post('/salas/', format='json').data['codigo']

    respuesta = _invitar(ana, 'beto', codigo)

    assert (respuesta.status_code, respuesta.data['codigo']) == (404, 'no_son_amigos')
    assert beto.get('/amigos/avisos/').data['invitaciones'] == []
    assert _invitar(ana, 'nadie', codigo).data['codigo'] == 'no_son_amigos'


def test_solo_se_invita_a_la_sala_en_que_se_esta_y_desde_el_lobby(salas):
    ana, _ = amigos('ana', 'beto')
    ajena = armar_sala(salas, ['carla', 'dani'])
    sin_sala = _invitar(ana, 'beto', ajena)
    assert (sin_sala.status_code, sin_sala.data['codigo']) == (409, 'no_estas_en_esa_sala')

    propia = ana.post('/salas/', format='json').data['codigo']
    assert _invitar(ana, 'beto', 'NOEXIS').data['codigo'] == 'no_estas_en_esa_sala'
    assert _invitar(ana, 'beto', None).data['codigo'] == 'no_estas_en_esa_sala'
    assert propia


def test_no_se_invita_desde_una_sala_que_ya_empezo(salas):
    ana, _ = amigos('ana', 'beto')
    codigo = ana.post('/salas/', format='json').data['codigo']
    cliente_de('carla').post(f'/salas/{codigo}/unirse/', format='json')
    ana.post(f'/salas/{codigo}/empezar/', format='json')

    assert _invitar(ana, 'beto', codigo).data['codigo'] == 'no_estas_en_esa_sala'


def test_no_se_invita_desde_una_sala_de_la_cola(salas):
    ana, _ = amigos('ana', 'beto')
    sala = salas.crear_emparejada(['ana', 'carla'], 2)

    assert _invitar(ana, 'beto', sala.codigo).data['codigo'] == 'no_estas_en_esa_sala'


def test_la_invitacion_vence_a_los_dos_minutos(reloj):
    ana, beto = amigos('ana', 'beto')
    codigo = ana.post('/salas/', format='json').data['codigo']
    _invitar(ana, 'beto', codigo)

    reloj.avanzar(SEGUNDOS_DE_INVITACION - 1)
    ana.get(f'/salas/{codigo}/')  # sigue en la sala
    assert len(beto.get('/amigos/avisos/').data['invitaciones']) == 1
    reloj.avanzar(2)
    ana.get(f'/salas/{codigo}/')

    assert beto.get('/amigos/avisos/').data['invitaciones'] == []


def test_si_la_sala_se_cierra_o_empieza_la_invitacion_ya_no_aparece():
    ana, beto = amigos('ana', 'beto')
    codigo = ana.post('/salas/', format='json').data['codigo']
    _invitar(ana, 'beto', codigo)

    ana.post(f'/salas/{codigo}/rendirse/', format='json')  # el anfitrión cierra el lobby

    assert beto.get('/amigos/avisos/').data['invitaciones'] == []


def test_rechazar_la_invitacion_la_borra_y_rechazar_dos_veces_no_rompe():
    ana, beto = amigos('ana', 'beto')
    codigo = ana.post('/salas/', format='json').data['codigo']
    _invitar(ana, 'beto', codigo)

    assert beto.delete('/amigos/invitaciones/ana/').status_code == 204
    assert beto.delete('/amigos/invitaciones/ana/').status_code == 204

    assert beto.get('/amigos/avisos/').data['invitaciones'] == []


def test_invitar_de_nuevo_reemplaza_a_la_anterior_y_cada_amigo_ve_la_suya():
    ana, beto = amigos('ana', 'beto')
    carla, _ = amigos('carla', 'beto')
    ca = ana.post('/salas/', format='json').data['codigo']
    cc = carla.post('/salas/', format='json').data['codigo']
    _invitar(ana, 'beto', ca)
    _invitar(ana, 'beto', ca)
    _invitar(carla, 'beto', cc)

    invitaciones = beto.get('/amigos/avisos/').data['invitaciones']

    assert sorted((i['de'], i['codigo']) for i in invitaciones) == [('ana', ca), ('carla', cc)]


def test_el_invitado_puede_entrar_a_la_sala_con_el_codigo():
    ana, beto = amigos('ana', 'beto')
    codigo = ana.post('/salas/', format='json').data['codigo']
    _invitar(ana, 'beto', codigo)

    aviso = beto.get('/amigos/avisos/').data['invitaciones'][0]

    assert beto.post(f"/salas/{aviso['codigo']}/unirse/", format='json').status_code == 200
