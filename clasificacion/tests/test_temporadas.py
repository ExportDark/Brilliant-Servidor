"""Las temporadas: la foto de cada cuenta, el reinicio suave y lo que ve la app."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from clasificacion import ligas
from clasificacion.models import Clasificacion, Temporada, TemporadaJugada
from clasificacion.temporadas import SIGMA_MINIMA, nueva_temporada, temporada_actual

from .ayudantes import clasificada, partida
from .conftest import cliente_de

pytestmark = pytest.mark.django_db


def test_la_base_nueva_empieza_en_la_temporada_1_y_las_partidas_pertenecen_a_ella():
    assert temporada_actual().numero == 1
    guardada = partida(('ana', 1), ('beto', 2))
    assert guardada.temporada.numero == 1


def test_cerrar_la_temporada_guarda_la_foto_de_cada_cuenta():
    clasificada('ana', 13, 45, partidas=20, victorias=9, mejor_indice=15)
    partida(('beto', 1), ('carla', 2))  # beto y carla siguen clasificándose

    nueva = nueva_temporada()

    assert nueva.numero == 2 and nueva.termino is None
    primera = Temporada.objects.get(numero=1)
    assert primera.termino is not None
    foto = TemporadaJugada.objects.get(usuario__username='ana', temporada=primera)
    assert (foto.clasificado, foto.indice_de_liga, foto.lp, foto.partidas, foto.victorias, foto.mejor_indice) == (
        True, 13, 45, 20, 9, 15,
    )
    assert TemporadaJugada.objects.get(usuario__username='beto', temporada=primera).clasificado is False


def test_el_reinicio_es_suave_la_habilidad_baja_a_la_mitad_y_hay_que_volver_a_clasificarse():
    cuenta = clasificada('ana', 20, 80, mu=35, colchon=2, partidas=30, victorias=15)
    cuenta.sigma = 2.0
    cuenta.save()

    nueva_temporada()
    cuenta.refresh_from_db()

    assert cuenta.mu == pytest.approx(30)  # 25 + (35 - 25) / 2
    assert cuenta.sigma == SIGMA_MINIMA
    assert (cuenta.indice_de_liga, cuenta.lp, cuenta.colchon, cuenta.mejor_indice) == (0, 0, 0, 0)
    assert (cuenta.partidas, cuenta.victorias, cuenta.jugadas_de_clasificacion) == (0, 0, 0)


def test_quien_estaba_por_debajo_del_promedio_sube_un_poco_y_el_historial_queda():
    cuenta = clasificada('ana', 2, 10, mu=15)
    partida(('ana', 1), ('beto', 2))
    jugada_antes = cliente_de('ana').get('/clasificacion/jugadores/ana/').data['partidas_recientes']
    cuenta.refresh_from_db()
    mu_antes = cuenta.mu
    assert mu_antes < 25

    nueva_temporada()
    cuenta.refresh_from_db()

    assert cuenta.mu == pytest.approx(25 + (mu_antes - 25) / 2)
    assert mu_antes < cuenta.mu < 25
    assert cliente_de('ana').get('/clasificacion/jugadores/ana/').data['partidas_recientes'] == jugada_antes


def test_las_partidas_nuevas_van_a_la_temporada_nueva():
    partida(('ana', 1), ('beto', 2))
    nueva_temporada()

    otra = partida(('ana', 1), ('beto', 2))

    assert otra.temporada.numero == 2


def test_la_api_dice_en_que_temporada_estamos_y_el_perfil_trae_las_pasadas():
    clasificada('ana', 13, 45, partidas=20, victorias=9, mejor_indice=15)
    ana = cliente_de('ana')
    assert ana.get('/clasificacion/').data['temporada']['numero'] == 1

    nueva_temporada()

    assert ana.get('/clasificacion/yo/').data['temporada']['numero'] == 2
    perfil = ana.get('/clasificacion/jugadores/ana/').data
    [pasada] = perfil['temporadas_pasadas']
    assert pasada['temporada'] == 1
    assert pasada['rango']['nombre'] == 'Oro II' and pasada['rango']['lp'] == 45
    assert pasada['mejor_liga'] == 'Platino V'
    assert (pasada['partidas'], pasada['victorias']) == (20, 9)
    assert perfil['rango']['clasificado'] is False, 'en la nueva, a clasificarse otra vez'


def test_quien_no_se_clasifico_en_la_temporada_pasada_sale_sin_liga():
    partida(('ana', 1), ('beto', 2))
    nueva_temporada()

    [pasada] = cliente_de('ana').get('/clasificacion/jugadores/ana/').data['temporadas_pasadas']

    assert pasada['rango']['clasificado'] is False and pasada['mejor_liga'] is None


def test_un_retador_de_la_temporada_pasada_sale_como_retador():
    clasificada('ana', ligas.INDICE_DE_MAESTRO, 340, partidas=30)

    nueva_temporada()

    [pasada] = cliente_de('ana').get('/clasificacion/jugadores/ana/').data['temporadas_pasadas']
    assert pasada['rango']['nombre'] == 'Retador'


def test_la_tabla_lista_a_los_que_siguen_en_clasificacion_con_cuantas_llevan():
    partida(('ana', 1), ('beto', 2))
    partida(('ana', 1), ('beto', 2))
    partida(('ana', 1), ('carla', 2))

    datos = cliente_de('ana').get('/clasificacion/').data

    assert datos['en_clasificacion'] == 3
    assert datos['clasificandose'][0] == {'usuario': 'ana', 'jugadas_de_clasificacion': 3, 'marco': None}
    assert {c['usuario'] for c in datos['clasificandose']} == {'ana', 'beto', 'carla'}


def test_un_maestro_que_no_juega_hace_dos_semanas_deja_de_ser_retador():
    clasificada('ana', ligas.INDICE_DE_MAESTRO, 340)
    clasificada('beto', ligas.INDICE_DE_MAESTRO, 120)
    Clasificacion.objects.filter(usuario__username='ana').update(actualizada=timezone.now() - timedelta(days=15))

    tabla = cliente_de('carla').get('/clasificacion/').data['jugadores']

    nombres = {f['usuario']: f['rango']['nombre'] for f in tabla}
    assert nombres == {'beto': 'Retador', 'ana': 'Maestro'}


def test_el_comando_cierra_la_temporada_y_lo_cuenta(capsys):
    clasificada('ana', 13, 45)

    call_command('nueva_temporada')

    assert 'Terminó la temporada 1' in capsys.readouterr().out
    assert temporada_actual().numero == 2


def test_quien_no_jugo_en_la_temporada_no_recibe_foto_pero_si_el_reinicio():
    clasificada('ana', 13, 45, partidas=20, victorias=9, mu=35)
    inactiva = clasificada('beto', 13, 45, partidas=0, mu=35)

    nueva_temporada()
    inactiva.refresh_from_db()

    assert TemporadaJugada.objects.filter(usuario__username='ana').count() == 1
    assert not TemporadaJugada.objects.filter(usuario__username='beto').exists()
    assert inactiva.mu == pytest.approx(30) and inactiva.jugadas_de_clasificacion == 0


def test_quien_solo_jugo_la_temporada_1_no_tiene_una_fila_vacia_en_la_2():
    partida(('ana', 1), ('beto', 2))
    nueva_temporada()
    nueva_temporada()

    pasadas = cliente_de('ana').get('/clasificacion/jugadores/ana/').data['temporadas_pasadas']

    assert [p['temporada'] for p in pasadas] == [1]
