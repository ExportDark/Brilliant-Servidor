"""La cola de "Buscar partida": quién se junta con quién, la propuesta de partida, aceptar y
rechazar, y que nadie esté en la cola y en una sala a la vez. Con el reloj en la mano del test."""

import pytest

from salas import cola as c
from salas.dominio import ErrorDeSala

from .ayudantes import armar_sala


def buscar(salas, usuario, mmr=1000):
    return salas.cola.entrar(usuario, mmr)


def latir(salas, usuarios):
    """Que [usuarios] le pregunten a la cola, como hace la app cada segundo."""
    return {u: salas.cola.estado(u) for u in usuarios}


def avanzar(salas, reloj, segundos, usuarios):
    """Avanza el reloj de a un segundo, con los [usuarios] preguntando en cada uno."""
    for _ in range(int(segundos)):
        reloj.avanzar(1)
        latir(salas, usuarios)


def test_uno_solo_busca_y_la_espera_se_cuenta(salas, reloj):
    estado = buscar(salas, 'ana')
    assert estado['estado'] == 'buscando' and estado['segundos'] == 0 and estado['buscando'] == 1

    avanzar(salas, reloj, 7, ['ana'])

    assert salas.cola.estado('ana')['segundos'] == 7


def test_entrar_dos_veces_no_reinicia_lo_que_lleva_esperando(salas, reloj):
    buscar(salas, 'ana')
    avanzar(salas, reloj, 5, ['ana'])

    assert buscar(salas, 'ana')['segundos'] == 5


def test_con_cuatro_buscando_se_arma_una_propuesta_de_cuatro_de_una_vez(salas):
    for usuario in ['ana', 'beto', 'carla', 'dani']:
        buscar(salas, usuario)

    estado = latir(salas, ['ana'])['ana']

    assert estado['estado'] == 'propuesta'
    assert (estado['jugadores'], estado['aceptaron'], estado['acepte']) == (4, 0, False)
    assert estado['segundos'] == c.SEGUNDOS_PARA_ACEPTAR


def test_con_dos_o_tres_hay_que_esperar_a_que_la_cola_baje_el_tamano(salas, reloj):
    buscar(salas, 'ana')
    buscar(salas, 'beto')
    buscar(salas, 'carla')
    avanzar(salas, reloj, c.SEGUNDOS_PARA_BAJAR_A_3 - 2, ['ana', 'beto', 'carla'])
    assert salas.cola.estado('ana')['estado'] == 'buscando', 'todavía busca de 4'

    avanzar(salas, reloj, 3, ['ana', 'beto', 'carla'])
    assert salas.cola.estado('ana')['estado'] == 'propuesta'
    assert salas.cola.estado('ana')['jugadores'] == 3


def test_con_dos_se_arma_pasado_el_minuto(salas, reloj):
    buscar(salas, 'ana')
    buscar(salas, 'beto')

    avanzar(salas, reloj, c.SEGUNDOS_PARA_BAJAR_A_2 - 1, ['ana', 'beto'])
    assert salas.cola.estado('ana')['estado'] == 'buscando'
    avanzar(salas, reloj, 2, ['ana', 'beto'])

    estado = salas.cola.estado('ana')
    assert (estado['estado'], estado['jugadores']) == ('propuesta', 2)


def test_nunca_se_juntan_mas_de_cuatro(salas):
    for usuario in ['ana', 'beto', 'carla', 'dani', 'eli', 'fer']:
        buscar(salas, usuario)

    estados = latir(salas, ['ana', 'eli', 'fer'])

    assert estados['ana']['jugadores'] == 4
    assert estados['fer']['estado'] == 'buscando', 'los que sobran siguen esperando'


def test_se_juntan_los_de_mmr_parecido_y_los_lejanos_esperan(salas, reloj):
    buscar(salas, 'ana', 1000)
    buscar(salas, 'beto', 1050)
    buscar(salas, 'carla', 1900)  # muy lejos
    buscar(salas, 'dani', 1100)
    avanzar(salas, reloj, c.SEGUNDOS_PARA_BAJAR_A_3 + 1, ['ana', 'beto', 'carla', 'dani'])

    estados = latir(salas, ['ana', 'beto', 'carla', 'dani'])

    assert [estados[u]['estado'] for u in ['ana', 'beto', 'dani']] == ['propuesta'] * 3
    assert estados['carla']['estado'] == 'buscando'


def test_la_ventana_de_mmr_se_agranda_con_la_espera(salas, reloj):
    buscar(salas, 'ana', 1000)
    buscar(salas, 'beto', 1900)
    avanzar(salas, reloj, c.SEGUNDOS_PARA_BAJAR_A_2, ['ana', 'beto'])
    assert salas.cola.estado('ana')['estado'] == 'buscando', 'a 60 s todavía hay 900 de diferencia'

    avanzar(salas, reloj, 20, ['ana', 'beto'])

    assert salas.cola.estado('ana')['estado'] == 'propuesta'


def _propuesta_de_dos(salas, reloj, usuarios=('ana', 'beto')):
    """Busca con [usuarios] hasta que la cola les propone una partida (con 2 pasado el minuto,
    con 3 a los 30 s)."""
    for u in usuarios:
        buscar(salas, u)
    for _ in range(c.SEGUNDOS_PARA_BAJAR_A_2 + 1):
        if salas.cola.estado(usuarios[0])['estado'] == 'propuesta':
            break
        avanzar(salas, reloj, 1, list(usuarios))
    assert salas.cola.estado(usuarios[0])['estado'] == 'propuesta'


def test_si_todos_aceptan_se_arma_la_sala_y_empieza_en_el_reparto(salas, reloj):
    _propuesta_de_dos(salas, reloj)

    assert salas.cola.aceptar('ana')['acepte'] is True
    assert salas.cola.estado('beto')['aceptaron'] == 1
    salas.cola.aceptar('beto')

    lista = salas.cola.estado('ana')
    assert lista['estado'] == 'lista'
    sala = salas._salas[lista['codigo']]
    assert (sala.estado, sala.emparejada, sorted(sala.jugadores)) == ('preparando', True, ['ana', 'beto'])
    assert salas.cola.estado('beto')['codigo'] == lista['codigo']
    assert salas.cola.cuantos_buscan() == 0


def test_quien_rechaza_sale_de_la_cola_y_los_demas_vuelven_con_su_espera(salas, reloj):
    _propuesta_de_dos(salas, reloj, ('ana', 'beto', 'carla'))
    espera = salas.cola.estado('ana')

    salas.cola.rechazar('beto')

    beto = salas.cola.estado('beto')
    assert (beto['estado'], beto['motivo']) == ('fuera', c.RECHAZASTE)
    ana = salas.cola.estado('ana')
    assert ana['estado'] == 'buscando' and ana['aviso'] == c.ALGUIEN_NO_ACEPTO
    assert ana['segundos'] >= c.SEGUNDOS_PARA_BAJAR_A_3, 'no pierde lo que ya esperó'
    assert espera['estado'] == 'propuesta'


def test_quien_no_acepta_a_tiempo_sale_y_quien_acepto_vuelve_a_la_cola(salas, reloj):
    _propuesta_de_dos(salas, reloj, ('ana', 'beto', 'carla'))
    salas.cola.aceptar('ana')

    avanzar(salas, reloj, c.SEGUNDOS_PARA_ACEPTAR, ['ana', 'beto', 'carla'])

    assert salas.cola.estado('beto')['motivo'] == c.NO_ACEPTASTE
    assert salas.cola.estado('carla')['motivo'] == c.NO_ACEPTASTE
    ana = salas.cola.estado('ana')
    assert ana['estado'] == 'buscando' and ana['aviso'] == c.ALGUIEN_NO_ACEPTO


def test_quien_deja_de_preguntar_sale_de_la_cola(salas, reloj):
    buscar(salas, 'ana')
    buscar(salas, 'beto')

    avanzar(salas, reloj, c.SEGUNDOS_PARA_DESCONECTAR + 2, ['ana'])

    assert salas.cola.estado('ana')['buscando'] == 1
    assert salas.cola.estado('beto')['estado'] == 'fuera'


def test_aceptar_o_rechazar_sin_partida_encontrada_es_un_error(salas):
    buscar(salas, 'ana')

    for accion in (salas.cola.aceptar, salas.cola.rechazar):
        with pytest.raises(ErrorDeSala) as error:
            accion('ana')
        assert error.value.codigo == 'sin_partida_encontrada'


def test_salir_de_la_cola_y_salir_sin_estar_no_rompen_nada(salas):
    buscar(salas, 'ana')

    assert salas.cola.salir('ana')['estado'] == 'fuera'
    assert salas.cola.salir('ana')['estado'] == 'fuera'
    assert salas.cola.cuantos_buscan() == 0


def test_salir_con_una_partida_encontrada_cuenta_como_rechazarla(salas, reloj):
    _propuesta_de_dos(salas, reloj, ('ana', 'beto', 'carla'))

    salas.cola.salir('ana')

    assert salas.cola.estado('ana')['estado'] == 'fuera'
    assert salas.cola.estado('beto')['aviso'] == c.ALGUIEN_NO_ACEPTO


def test_en_la_cola_no_se_puede_crear_ni_unirse_a_una_sala(salas):
    codigo = armar_sala(salas, ['beto', 'carla'])
    buscar(salas, 'ana')

    with pytest.raises(ErrorDeSala) as error:
        salas.crear('ana')
    assert error.value.codigo == 'ya_estas_en_la_cola'
    with pytest.raises(ErrorDeSala) as error:
        salas.unirse(codigo, 'ana')
    assert error.value.codigo == 'ya_estas_en_la_cola'


def test_en_una_sala_no_se_puede_buscar_partida(salas):
    armar_sala(salas, ['ana', 'beto'])

    with pytest.raises(ErrorDeSala) as error:
        buscar(salas, 'ana')

    assert error.value.codigo == 'ya_estas_en_una_sala'


def test_despues_de_una_partida_se_puede_volver_a_buscar(salas, reloj):
    _propuesta_de_dos(salas, reloj)
    salas.cola.aceptar('ana')
    salas.cola.aceptar('beto')
    codigo = salas.cola.estado('ana')['codigo']
    salas.rendirse(codigo, 'ana')

    assert buscar(salas, 'ana')['estado'] == 'buscando'


def test_la_partida_lista_se_olvida_si_nadie_la_recoge(salas, reloj):
    _propuesta_de_dos(salas, reloj)
    salas.cola.aceptar('ana')
    salas.cola.aceptar('beto')

    reloj.avanzar(c.SEGUNDOS_DE_LISTA + 1)

    assert salas.cola.estado('ana')['estado'] == 'fuera'


def test_quien_se_cae_de_la_cola_por_no_preguntar_lo_sabe_al_volver(salas, reloj):
    buscar(salas, 'ana')
    buscar(salas, 'beto')

    avanzar(salas, reloj, c.SEGUNDOS_PARA_DESCONECTAR + 2, ['ana'])

    estado = salas.cola.estado('beto')
    assert (estado['estado'], estado['motivo']) == ('fuera', c.SIN_RESPUESTA)


def test_si_no_se_puede_armar_la_sala_nadie_se_pierde_y_vuelven_a_la_cola(salas, reloj, monkeypatch):
    _propuesta_de_dos(salas, reloj)

    def falla(*_):
        raise ErrorDeSala('jugadores_invalidos', 'No se puede.', 409)

    monkeypatch.setattr(salas, 'crear_emparejada', falla)
    salas.cola.aceptar('ana')
    salas.cola.aceptar('beto')

    for usuario in ('ana', 'beto'):
        estado = salas.cola.estado(usuario)
        # Siguen en la cola (y como siguen juntos, la cola les vuelve a proponer la partida,
        # con nadie aceptada todavía): ninguno quedó fuera ni con una sala fantasma.
        assert estado['estado'] in ('buscando', 'propuesta')
        assert estado.get('aceptaron', 0) == 0
    assert salas.cola.cuantos_buscan() == 2
    assert salas._salas == {}
