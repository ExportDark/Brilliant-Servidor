"""Lo que se lleva cada quien al cerrar una temporada: la insignia, el marco del emblema, el
resumen (que se ve una sola vez) y las tablas finales."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from rest_framework.test import APIClient

from amigos.models import Amistad
from amigos.servicio import lista_de
from clasificacion import ligas
from clasificacion.models import Temporada, TemporadaJugada
from clasificacion.temporadas import nueva_temporada, temporada_actual

from .ayudantes import clasificada, cuenta, partida
from .conftest import cliente_de

pytestmark = pytest.mark.django_db

MAESTRO = ligas.INDICE_DE_MAESTRO


def _temporada_con_gente():
    """Una temporada 1 con: ana (Oro, mejor Platino), beto (Retador), carla (clasificada en
    Plata) y dani (que sigue en clasificación). Después se cierra."""
    clasificada('ana', 12, 40, partidas=30, victorias=12, mejor_indice=17)
    clasificada('beto', MAESTRO, 340, partidas=40, victorias=20, mejor_indice=MAESTRO)
    clasificada('carla', 7, 10, partidas=9, victorias=2, mejor_indice=7)
    partida(('dani', 1), ('eli', 2))
    nueva_temporada()


def test_sin_sesion_las_rutas_nuevas_piden_sesion():
    anonimo = APIClient()

    assert anonimo.get('/clasificacion/temporadas/').status_code == 401
    assert anonimo.get('/clasificacion/temporadas/1/').status_code == 401
    assert anonimo.post('/clasificacion/temporadas/1/visto/').status_code == 401


def test_la_insignia_es_la_mejor_liga_de_la_temporada_o_retador_y_quien_no_se_clasifico_no_tiene():
    _temporada_con_gente()

    pasadas = {
        u: cliente_de(u).get(f'/clasificacion/jugadores/{u}/').data['temporadas_pasadas'][0]
        for u in ('ana', 'beto', 'dani')
    }

    assert pasadas['ana']['insignia'] == 'platino' and pasadas['beto']['insignia'] == 'retador'
    assert pasadas['dani']['insignia'] is None
    assert (pasadas['ana']['puesto'], pasadas['beto']['puesto'], pasadas['dani']['puesto']) == (2, 1, None)
    assert pasadas['ana']['de'] == 3, 'se clasificaron 3'


def test_el_perfil_trae_las_insignias_el_puesto_y_el_marco():
    _temporada_con_gente()

    ana = cliente_de('ana').get('/clasificacion/jugadores/ana/').data

    assert ana['insignias'] == [{'temporada': 1, 'liga': 'platino'}]
    assert ana['marco'] == 'platino'
    assert ana['puesto'] is None, 'ya no tiene rango: es la temporada nueva'
    clasificada('ana', 12, 40)
    assert cliente_de('beto').get('/clasificacion/jugadores/ana/').data['puesto'] == 1


def test_el_marco_sale_en_la_tabla_en_yo_en_los_amigos_y_en_los_que_se_clasifican():
    _temporada_con_gente()
    clasificada('ana', 12, 40)
    clasificada('beto', 14, 10)
    partida(('carla', 1), ('dani', 2))
    ana_cuenta = cuenta('ana')
    Amistad.objects.create(de=ana_cuenta, para=cuenta('beto'), aceptada=True)

    datos = cliente_de('ana').get('/clasificacion/', {'con_clasificandose': 1}).data

    marcos = {f['usuario']: f['marco'] for f in datos['jugadores']}
    assert marcos['ana'] == 'platino' and marcos['beto'] == 'retador'
    assert marcos['carla'] == 'plata', 'también quien todavía se está clasificando'
    assert marcos['dani'] is None, 'dani no se clasificó la temporada pasada'
    assert datos['yo']['fila']['marco'] == 'platino'
    assert cliente_de('ana').get('/clasificacion/yo/').data['marco'] == 'platino'
    assert lista_de(ana_cuenta, lambda nombres: {})['amigos'][0]['marco'] == 'retador'


def test_el_marco_es_el_de_la_ultima_temporada_y_cambia_en_el_siguiente_cierre():
    _temporada_con_gente()
    assert cliente_de('ana').get('/clasificacion/yo/').data['marco'] == 'platino'
    clasificada('ana', 22, 10, mejor_indice=22, partidas=12)  # esta temporada llega a Diamante

    nueva_temporada()

    assert cliente_de('ana').get('/clasificacion/yo/').data['marco'] == 'diamante'
    assert cliente_de('beto').get('/clasificacion/yo/').data['marco'] is None, 'beto no jugó la 2'


def test_sin_temporadas_cerradas_nadie_tiene_marco_ni_resumen():
    clasificada('ana', 12, 40)

    datos = cliente_de('ana').get('/clasificacion/yo/').data

    assert (datos['marco'], datos['insignias'], datos['resumen_pendiente']) == (None, [], None)


def test_el_resumen_esta_pendiente_hasta_que_se_ve_y_despues_no_vuelve():
    _temporada_con_gente()
    ana = cliente_de('ana')

    resumen = ana.get('/clasificacion/yo/').data['resumen_pendiente']

    assert resumen['temporada'] == 1 and resumen['puesto'] == 2 and resumen['de'] == 3
    assert resumen['rango']['nombre'] == 'Oro III' and resumen['rango']['lp'] == 40
    assert resumen['insignia'] == {'temporada': 1, 'liga': 'platino'}
    assert (resumen['partidas'], resumen['victorias']) == (30, 12)
    assert ana.get('/clasificacion/yo/').data['resumen_pendiente'] is not None, 'pregunta no lo gasta'

    assert ana.post('/clasificacion/temporadas/1/visto/').status_code == 204
    assert ana.post('/clasificacion/temporadas/1/visto/').status_code == 204, 'se puede repetir'

    assert ana.get('/clasificacion/yo/').data['resumen_pendiente'] is None
    assert cliente_de('beto').get('/clasificacion/yo/').data['resumen_pendiente'] is not None, 'cada quien el suyo'


def test_quien_no_clasifico_igual_ve_su_resumen_sin_puesto_ni_insignia():
    _temporada_con_gente()

    resumen = cliente_de('dani').get('/clasificacion/yo/').data['resumen_pendiente']

    assert resumen['puesto'] is None and resumen['insignia'] is None and resumen['rango']['clasificado'] is False


def test_quien_no_jugo_la_temporada_no_tiene_resumen_y_marcar_visto_da_404():
    _temporada_con_gente()
    cuenta('nuevo')
    nuevo = cliente_de('nuevo')

    assert nuevo.get('/clasificacion/yo/').data['resumen_pendiente'] is None
    respuesta = nuevo.post('/clasificacion/temporadas/1/visto/')
    assert (respuesta.status_code, respuesta.data['codigo']) == (404, 'temporada_no_encontrada')


def test_el_resumen_es_siempre_el_de_la_ultima_temporada_cerrada():
    _temporada_con_gente()
    clasificada('ana', 22, 10, mejor_indice=22, partidas=12)
    nueva_temporada()

    resumen = cliente_de('ana').get('/clasificacion/yo/').data['resumen_pendiente']

    assert resumen['temporada'] == 2 and resumen['insignia']['liga'] == 'diamante'


def test_la_lista_de_temporadas_trae_las_cerradas_y_cuantos_se_clasificaron():
    _temporada_con_gente()
    nueva_temporada()

    datos = cliente_de('ana').get('/clasificacion/temporadas/').data

    assert datos['actual']['numero'] == 3
    assert [(t['numero'], t['clasificados']) for t in datos['temporadas']] == [(2, 0), (1, 3)]
    assert datos['temporadas'][1]['termino'] and datos['temporadas'][1]['empezo']


def test_la_tabla_final_va_por_paginas_en_el_orden_del_puesto_final_y_trae_mi_puesto():
    _temporada_con_gente()
    cliente = cliente_de('carla')

    todo = cliente.get('/clasificacion/temporadas/1/').data
    segunda = cliente.get('/clasificacion/temporadas/1/', {'desde': 1, 'cuantos': 1}).data

    assert todo['temporada']['numero'] == 1 and todo['total'] == 3
    assert [(f['puesto'], f['usuario']) for f in todo['jugadores']] == [(1, 'beto'), (2, 'ana'), (3, 'carla')]
    assert todo['jugadores'][0]['rango']['liga'] == 'retador' and todo['jugadores'][0]['insignia'] == 'retador'
    assert todo['jugadores'][1]['rango']['nombre'] == 'Oro III' and todo['jugadores'][1]['insignia'] == 'platino'
    assert [f['usuario'] for f in segunda['jugadores']] == ['ana'] and segunda['desde'] == 1
    assert todo['yo']['puesto'] == 3 and todo['yo']['fila']['usuario'] == 'carla'
    assert cliente_de('dani').get('/clasificacion/temporadas/1/').data['yo'] == {'puesto': None, 'fila': None}


def test_la_tabla_final_de_una_temporada_en_curso_o_inexistente_da_404_y_una_consulta_mala_400():
    _temporada_con_gente()
    cliente = cliente_de('ana')

    actual = cliente.get('/clasificacion/temporadas/2/')
    assert (actual.status_code, actual.data['codigo']) == (404, 'temporada_en_curso')
    nada = cliente.get('/clasificacion/temporadas/9/')
    assert (nada.status_code, nada.data['codigo']) == (404, 'temporada_no_encontrada')
    mala = cliente.get('/clasificacion/temporadas/1/', {'cuantos': 0})
    assert (mala.status_code, mala.data['codigo']) == (400, 'consulta_invalida')


def test_una_temporada_vencida_que_nadie_cerro_sale_en_la_lista_y_su_tabla_final_se_puede_ver():
    clasificada('ana', 12, 40, partidas=3)
    vencida = temporada_actual()
    Temporada.objects.filter(pk=vencida.pk).update(termina_el=timezone.now() - timedelta(hours=1))

    # La primera petición después de la fecha es la de las temporadas: igual sale la que venció.
    lista = cliente_de('ana').get('/clasificacion/temporadas/').data
    assert lista['actual']['numero'] == 2 and [t['numero'] for t in lista['temporadas']] == [1]

    Temporada.objects.filter(numero=2).update(termina_el=timezone.now() - timedelta(minutes=1))
    # Y si la primera es la de su tabla final, se cierra antes de leerla (no da "en curso").
    tabla = cliente_de('ana').get('/clasificacion/temporadas/2/')
    assert tabla.status_code == 200 and tabla.data['temporada']['numero'] == 2


def test_una_cuenta_borrada_deja_un_hueco_en_la_tabla_final_sin_romperla():
    _temporada_con_gente()
    get_user_model().objects.get(username='ana').delete()

    datos = cliente_de('carla').get('/clasificacion/temporadas/1/').data

    assert [(f['puesto'], f['usuario']) for f in datos['jugadores']] == [(1, 'beto'), (3, 'carla')]
    assert datos['total'] == 2


@pytest.mark.django_db(transaction=True)
def test_la_migracion_0007_deja_como_vistos_los_resumenes_de_las_temporadas_ya_cerradas():
    def migrar(destino):
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate([('clasificacion', destino)])
        return ejecutor.loader.project_state([('clasificacion', destino)]).apps

    antes = migrar('0006_temporadas_con_fecha')
    try:
        Temp = antes.get_model('clasificacion', 'Temporada')
        Foto = antes.get_model('clasificacion', 'TemporadaJugada')
        usuario = get_user_model().objects.create(username='ana')
        temporada = Temp.objects.get_or_create(numero=1, defaults={'empezo': timezone.now()})[0]
        Foto.objects.create(
            usuario_id=usuario.id, temporada=temporada, clasificado=True, indice_de_liga=3, lp=0,
            partidas=5, victorias=1, mejor_indice=3,
        )

        despues = migrar('0007_recompensas')

        assert despues.get_model('clasificacion', 'TemporadaJugada').objects.get().resumen_visto is True
    finally:
        migrar('0007_recompensas')
    assert TemporadaJugada.objects.count() >= 0 and Temporada.objects.count() >= 0
