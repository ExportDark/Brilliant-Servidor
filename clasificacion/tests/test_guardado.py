"""Una partida jugada por la API queda guardada, una sola vez, con cada participante."""

import pytest
from django.contrib.auth import get_user_model

from clasificacion.models import Participacion, PartidaClasificatoria

from .ayudantes import jugar_hasta_la_ronda_1

pytestmark = pytest.mark.django_db


def test_una_partida_terminada_queda_guardada_con_su_puesto_de_cada_uno(salas, reloj):
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto', 'carla'])
    assert PartidaClasificatoria.objects.count() == 0  # sigue jugándose

    clientes['carla'].post(f'/salas/{codigo}/rendirse/', format='json')
    assert PartidaClasificatoria.objects.count() == 0  # la partida sigue con dos
    reloj.avanzar(2)
    clientes['ana'].get(f'/salas/{codigo}/')  # ana y beto siguen ahí
    clientes['beto'].get(f'/salas/{codigo}/')
    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    [partida] = PartidaClasificatoria.objects.all()
    assert (partida.codigo, partida.nivel, partida.jugadores, partida.motivo) == (
        codigo, 2, 3, 'ultimo_jugador',
    )
    filas = {p.nombre: (p.puesto, p.estado) for p in partida.participaciones.all()}
    assert filas == {'ana': (1, 'activo'), 'beto': (2, 'se_rindio'), 'carla': (3, 'se_rindio')}
    assert partida.participaciones.get(nombre='ana').usuario.get_username() == 'ana'


def test_preguntar_por_la_sala_terminada_no_la_guarda_otra_vez(salas):
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])
    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    for _ in range(3):
        clientes['ana'].get(f'/salas/{codigo}/')

    assert PartidaClasificatoria.objects.count() == 1


def test_una_sala_que_se_cerro_en_el_lobby_no_se_guarda(salas):
    from .conftest import cliente_de

    ana, beto = cliente_de('ana'), cliente_de('beto')
    codigo = ana.post('/salas/', format='json').data['codigo']
    beto.post(f'/salas/{codigo}/unirse/', format='json')

    ana.post(f'/salas/{codigo}/rendirse/', format='json')

    assert PartidaClasificatoria.objects.count() == 0


def test_si_una_cuenta_se_borro_a_mitad_de_partida_los_demas_igual_quedan_guardados(salas):
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto', 'carla'])
    get_user_model().objects.get(username='carla').delete()

    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')
    clientes['ana'].post(f'/salas/{codigo}/rendirse/', format='json')  # el anfitrión: gana carla

    [partida] = PartidaClasificatoria.objects.all()
    carla = partida.participaciones.get(nombre='carla')
    assert carla.usuario is None
    assert {p.nombre for p in partida.participaciones.all()} == {'ana', 'beto', 'carla'}


def test_borrar_una_cuenta_despues_deja_su_nombre_en_el_historial_de_los_demas(salas):
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])
    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    get_user_model().objects.get(username='beto').delete()

    beto = Participacion.objects.get(nombre='beto')
    assert beto.usuario is None
    assert Participacion.objects.filter(nombre='ana', usuario__isnull=False).count() == 1


def test_si_guardar_falla_el_pedido_igual_responde(salas, monkeypatch):
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])

    def roto(_resumen):
        raise RuntimeError('la base se cayó')

    monkeypatch.setattr('clasificacion.guardado.guardar', roto)
    respuesta = clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    assert respuesta.status_code == 200
    assert respuesta.data['estado'] == 'terminada'
