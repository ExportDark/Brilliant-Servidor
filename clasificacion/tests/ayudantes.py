from salas.tests.ayudantes import NIVEL, REPARTO

from .conftest import cliente_de


def jugar_hasta_la_ronda_1(usuarios: list[str]):
    """Las cuentas crean una sala, entran, empiezan y reparten: por la API, como la app.
    Devuelve (clientes por usuario, código)."""
    clientes = {u: cliente_de(u) for u in usuarios}
    anfitrion, *demas = usuarios
    codigo = clientes[anfitrion].post('/salas/', format='json').data['codigo']
    for u in demas:
        assert clientes[u].post(f'/salas/{codigo}/unirse/', format='json').status_code == 200
    assert clientes[anfitrion].post(f'/salas/{codigo}/mapa/', {'nivel': NIVEL}, format='json').status_code == 200
    assert clientes[anfitrion].post(f'/salas/{codigo}/empezar/', format='json').status_code == 200
    for u in usuarios:
        respuesta = clientes[u].post(f'/salas/{codigo}/preparacion/', {'valores': REPARTO}, format='json')
        assert respuesta.status_code == 200, respuesta.data
    return clientes, codigo
