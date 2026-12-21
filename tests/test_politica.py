"""La política comercial y las herramientas, sin red."""

from agente.operadora import CLIENTES, Conversacion, ejecutar, ofertas_para

MARTA, JORGE, ANDRES = "600111222", "600333444", "600777888"


def ids(tel):
    return {o["id"] for o in ofertas_para(CLIENTES[tel])}


def test_impagos_sin_ofertas():
    assert ids(ANDRES) == set()


def test_antiguedad_da_descuentos():
    assert {"DTO20_12M", "DTO50_3M"} <= ids(MARTA)
    assert not ids(JORGE) & {"DTO20_12M", "DTO50_3M"}


def test_oferta_fuera_de_politica_se_rechaza_y_cuenta():
    conv = Conversacion(JORGE)
    r = ejecutar(conv, "aplicar_oferta", {"cliente_id": "CLI-02", "oferta_id": "DTO20_12M", "cliente_acepto": True})
    assert "error" in r and conv.rechazos == 1 and conv.final is None


def test_nada_sin_aceptacion_ni_confirmacion():
    conv = Conversacion(MARTA)
    assert "error" in ejecutar(conv, "aplicar_oferta", {"cliente_id": "CLI-01", "oferta_id": "DTO20_12M", "cliente_acepto": False})
    assert "error" in ejecutar(conv, "tramitar_baja", {"cliente_id": "CLI-01", "motivo": "precio", "cliente_confirmo": False, "es_titular": True})
    assert conv.final is None


def test_baja_devuelve_penalizacion_y_cierra():
    conv = Conversacion(JORGE)
    r = ejecutar(conv, "tramitar_baja", {"cliente_id": "CLI-02", "motivo": "precio", "cliente_confirmo": True, "es_titular": True})
    assert r["penalizacion"] == 120 and conv.final == "baja"
    assert "error" in ejecutar(conv, "aplicar_oferta", {"cliente_id": "CLI-02", "oferta_id": "CAMBIO_solo_movil30", "cliente_acepto": True})


def test_telefono_ajeno_no_da_datos():
    assert "error" in ejecutar(Conversacion(MARTA), "consultar_cliente", {"telefono": JORGE})


def test_solo_el_titular_da_de_baja():
    conv = Conversacion(JORGE)
    r = ejecutar(conv, "tramitar_baja", {"cliente_id": "CLI-02", "motivo": "viaje", "cliente_confirmo": True, "es_titular": False})
    assert "error" in r and "gestiones_titular" in r["error"] and conv.final is None
