"""Las partidas terminadas, para la clasificación: el dominio deja un resumen de cada una
(quién jugó y en qué puesto quedó), una sola vez, y sin tocar la base. Solo cuentan las salas
que armó la cola de "Buscar partida" (emparejadas); las de código son amistosas."""

from salas.dominio import SALA_CERRADA, ULTIMO_JUGADOR

from .ayudantes import REPARTO, armar_sala, empezar_partida, empezar_preparacion, pasar_tiempo


def _emparejada(salas, dados, usuarios, nivel=2):
    """Una partida que armó la cola, ya en la ronda 1 con todos preparados."""
    codigo = salas.crear_emparejada(usuarios, nivel).codigo
    dados.poner(1, 3)
    for usuario in usuarios:
        salas.preparar(codigo, usuario, REPARTO)
    return codigo


def _emparejada_en_reparto(salas, usuarios, nivel=2):
    return salas.crear_emparejada(usuarios, nivel).codigo


def _puestos(resumen) -> dict[str, int]:
    return {p.usuario: p.puesto for p in resumen.participantes}


def test_una_sala_que_cerro_el_anfitrion_en_el_lobby_no_cuenta(salas):
    codigo = armar_sala(salas, ['ana', 'beto'])

    salas.rendirse(codigo, 'ana')

    assert salas._salas[codigo].motivo == SALA_CERRADA
    assert salas.retirar_resumenes() == []


def test_una_partida_de_sala_con_codigo_es_amistosa_y_no_cuenta(salas, dados):
    codigo = empezar_partida(salas, dados, ['ana', 'beto'])

    salas.rendirse(codigo, 'beto')

    assert salas._salas[codigo].motivo == ULTIMO_JUGADOR
    assert salas.retirar_resumenes() == []


def test_cada_partida_sale_una_sola_vez(salas, dados):
    codigo = _emparejada(salas, dados, ['ana', 'beto'])
    assert salas.retirar_resumenes() == []  # sigue jugándose

    salas.rendirse(codigo, 'beto')

    resumenes = salas.retirar_resumenes()
    assert [r.codigo for r in resumenes] == [codigo]
    assert resumenes[0].motivo == ULTIMO_JUGADOR
    assert resumenes[0].nivel == salas._salas[codigo].nivel
    assert salas.retirar_resumenes() == []
    # Preguntar de nuevo por la sala terminada no la vuelve a contar.
    salas.estado(codigo, 'ana')
    assert salas.retirar_resumenes() == []


def test_los_activos_van_por_puntos_y_primeros_y_los_empatados_comparten_puesto(salas, dados):
    codigo = _emparejada(salas, dados, ['ana', 'beto', 'carla', 'dani'])
    sala = salas._salas[codigo]
    sala.jugadores['beto'].puntos, sala.jugadores['beto'].primeros = 5, 1
    sala.jugadores['carla'].puntos, sala.jugadores['carla'].primeros = 5, 1
    sala.jugadores['ana'].puntos = 9
    sala.jugadores['dani'].puntos = 2

    salas.rendirse(codigo, 'dani')
    salas._terminar(sala, 'tablero_lleno', ['ana'], salas._reloj())  # la partida se acaba aquí

    [resumen] = salas.retirar_resumenes()
    assert _puestos(resumen) == {'ana': 1, 'beto': 2, 'carla': 2, 'dani': 4}


def test_quien_se_va_queda_detras_de_todos_y_el_que_se_fue_antes_queda_mas_abajo(
    salas, dados, reloj
):
    codigo = _emparejada(salas, dados, ['ana', 'beto', 'carla', 'dani'])
    sala = salas._salas[codigo]
    # Los que se van tienen más puntos que quien se queda: da igual, quedan detrás.
    for usuario, puntos in [('beto', 20), ('carla', 15), ('dani', 12)]:
        sala.jugadores[usuario].puntos = puntos

    quedan = ['ana', 'beto', 'carla', 'dani']
    for usuario in ['dani', 'carla', 'beto']:
        reloj.avanzar(5)
        for presente in quedan:  # los que siguen le preguntan a la sala: no se desconectan
            salas.estado(codigo, presente)
        salas.rendirse(codigo, usuario)
        quedan.remove(usuario)

    [resumen] = salas.retirar_resumenes()
    assert _puestos(resumen) == {'ana': 1, 'beto': 2, 'carla': 3, 'dani': 4}
    assert {p.usuario: p.estado for p in resumen.participantes}['dani'] == 'se_rindio'


def test_irse_durante_el_reparto_cuenta(salas, reloj):
    codigo = _emparejada_en_reparto(salas, ['ana', 'beto', 'carla'])

    reloj.avanzar(3)
    salas.rendirse(codigo, 'beto')
    salas.estado(codigo, 'ana')
    salas.estado(codigo, 'carla')
    reloj.avanzar(3)
    salas.rendirse(codigo, 'ana')  # queda carla sola: gana

    [resumen] = salas.retirar_resumenes()
    assert _puestos(resumen) == {'carla': 1, 'ana': 2, 'beto': 3}


def test_quien_se_desconecta_queda_detras_con_su_estado(salas, dados, reloj):
    codigo = _emparejada(salas, dados, ['ana', 'beto'])

    pasar_tiempo(salas, reloj, codigo, ['ana'], 14)  # beto no le pregunta a la sala

    [resumen] = salas.retirar_resumenes()
    assert _puestos(resumen) == {'ana': 1, 'beto': 2}
    assert {p.usuario: p.estado for p in resumen.participantes}['beto'] == 'desconectado'


def test_el_resumen_trae_los_puntos_y_los_primeros_de_cada_uno(salas, dados):
    codigo = _emparejada(salas, dados, ['ana', 'beto'])
    sala = salas._salas[codigo]
    sala.jugadores['ana'].puntos, sala.jugadores['ana'].primeros = 7, 2

    salas.rendirse(codigo, 'beto')

    [resumen] = salas.retirar_resumenes()
    ana = next(p for p in resumen.participantes if p.usuario == 'ana')
    assert (ana.puntos, ana.primeros) == (7, 2)


def test_en_una_sala_emparejada_nadie_es_el_anfitrion_y_si_se_va_el_primero_la_partida_sigue(salas, dados, reloj):
    codigo = _emparejada(salas, dados, ['ana', 'beto', 'carla'])

    salas.rendirse(codigo, 'ana')  # el primero de la lista
    reloj.avanzar(2)
    salas.estado(codigo, 'beto')
    salas.estado(codigo, 'carla')

    assert salas._salas[codigo].estado != 'terminada'
    assert salas.retirar_resumenes() == []
    salas.rendirse(codigo, 'beto')  # queda carla sola: gana
    [resumen] = salas.retirar_resumenes()
    assert resumen.motivo == ULTIMO_JUGADOR
    assert _puestos(resumen) == {'carla': 1, 'beto': 2, 'ana': 3}
