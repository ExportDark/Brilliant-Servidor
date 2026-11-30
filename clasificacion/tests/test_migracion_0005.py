"""La migración 0005 corrige el historial: `cambio` decía lo que tocaba, no lo que se aplicó."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)


def _migrar(destino):
    ejecutor = MigrationExecutor(connection)
    ejecutor.migrate([('clasificacion', destino)])
    return ejecutor.loader.project_state([('clasificacion', destino)]).apps


def test_el_historial_con_colchon_o_suelo_queda_con_lo_que_de_verdad_se_perdio():
    antes = _migrar('0004_partidas_anuladas')
    try:
        Temporada = antes.get_model('clasificacion', 'Temporada')
        Partida = antes.get_model('clasificacion', 'PartidaClasificatoria')
        Participacion = antes.get_model('clasificacion', 'Participacion')
        from django.utils import timezone

        temporada = Temporada.objects.get_or_create(numero=1, defaults={'empezo': timezone.now()})[0]
        partida = Partida.objects.create(
            temporada=temporada, codigo='P1', nivel=1, jugadores=2, motivo='tablero_lleno', terminada=timezone.now(),
        )

        def hecha(nombre, antes_, lp_antes, despues, lp_despues, cambio):
            return Participacion.objects.create(
                partida=partida, nombre=nombre, puesto=1, puntos=0, primeros=0, estado='activo',
                rango_antes=antes_, lp_antes=lp_antes, rango_despues=despues, lp_despues=lp_despues, cambio=cambio,
            )

        colchon = hecha('colchon', 'plata-3', 5, 'plata-3', 0, -12)
        suelo = hecha('suelo', 'bronce-5', 4, 'bronce-5', 0, -20)
        normal = hecha('normal', 'plata-3', 40, 'plata-3', 28, -12)
        sube = hecha('sube', 'plata-3', 95, 'plata-2', 8, 13)
        baja = hecha('baja', 'plata-3', 2, 'plata-4', 75, -12)
        clasificacion = hecha('clasificacion', '', None, '', None, None)

        despues = _migrar('0005_cambio_aplicado')
        Participacion = despues.get_model('clasificacion', 'Participacion')
        leida = {p.nombre: p for p in Participacion.objects.all()}

        assert (leida['colchon'].cambio, leida['colchon'].proteccion) == (-5, 'colchon')
        assert (leida['suelo'].cambio, leida['suelo'].proteccion) == (-4, 'suelo')
        assert (leida['normal'].cambio, leida['normal'].proteccion, leida['normal'].movimiento) == (-12, '', '')
        assert (leida['sube'].cambio, leida['sube'].movimiento) == (13, 'sube')
        assert (leida['baja'].cambio, leida['baja'].movimiento) == (-12, 'baja')
        assert leida['clasificacion'].cambio is None
        assert colchon and suelo and normal and sube and baja and clasificacion
    finally:
        _migrar('0005_cambio_aplicado')
