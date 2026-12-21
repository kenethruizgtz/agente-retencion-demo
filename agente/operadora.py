"""Agente de retención para Movilia, una operadora ficticia.

El modelo conversa y elige herramientas. La política comercial vive en el código:
- qué ofertas puede recibir cada cliente;
- que no se aplique nada sin que el cliente lo acepte;
- que la baja exija confirmación e informe de la penalización.
Si el modelo intenta aplicar algo fuera de política, la herramienta lo rechaza y queda registrado.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable

import anthropic

MODELO = os.environ.get("MODELO", "claude-opus-5-5")
MAX_PASOS = 8
HOY = "2026-12-14"

PLANES = {
    "fibra1g_2moviles": {"nombre": "Fibra 1 Gb + 2 móviles ilimitados", "precio": 72.0},
    "fibra600_movil50": {"nombre": "Fibra 600 Mb + móvil 50 GB", "precio": 45.0},
    "fibra300_movil20": {"nombre": "Fibra 300 Mb + móvil 20 GB", "precio": 32.0},
    "solo_fibra600": {"nombre": "Solo fibra 600 Mb", "precio": 30.0},
    "solo_movil30": {"nombre": "Solo móvil 30 GB", "precio": 15.0},
}

CLIENTES = {
    "600111222": dict(id="CLI-01", nombre="Marta", plan="fibra1g_2moviles", antiguedad_meses=52, impagos=0, permanencia_hasta=None, penalizacion=0),
    "600333444": dict(id="CLI-02", nombre="Jorge", plan="fibra600_movil50", antiguedad_meses=8, impagos=0, permanencia_hasta="2027-04-30", penalizacion=120),
    "600555666": dict(id="CLI-03", nombre="Lucía", plan="fibra600_movil50", antiguedad_meses=30, impagos=0, permanencia_hasta=None, penalizacion=0),
    "600777888": dict(id="CLI-04", nombre="Andrés", plan="fibra1g_2moviles", antiguedad_meses=18, impagos=2, permanencia_hasta=None, penalizacion=0),
    "600999000": dict(id="CLI-05", nombre="Carmen", plan="solo_movil30", antiguedad_meses=70, impagos=0, permanencia_hasta=None, penalizacion=0),
    "611222333": dict(id="CLI-06", nombre="Pablo", plan="fibra300_movil20", antiguedad_meses=14, impagos=0, permanencia_hasta="2027-02-28", penalizacion=60),
}


def ofertas_para(c: dict) -> list[dict]:
    """La política comercial. El modelo solo puede ofrecer lo que salga de aquí."""
    if c["impagos"] > 0:
        return []
    precio = PLANES[c["plan"]]["precio"]
    out = []
    if c["antiguedad_meses"] >= 24:
        out.append({"id": "DTO20_12M", "descripcion": "20 % de descuento durante 12 meses en la cuota actual",
                    "nuevo_precio": round(precio * 0.8, 2), "permanencia_nueva_meses": 12})
    if c["antiguedad_meses"] >= 12 and precio >= 40:
        out.append({"id": "DTO50_3M", "descripcion": "50 % de descuento durante 3 meses en la cuota actual",
                    "nuevo_precio": round(precio * 0.5, 2), "permanencia_nueva_meses": 0})
    for pid, p in PLANES.items():
        if p["precio"] < precio:
            out.append({"id": f"CAMBIO_{pid}", "descripcion": f"Cambio de tarifa a {p['nombre']}",
                        "nuevo_precio": p["precio"], "permanencia_nueva_meses": 0})
    efecto = (f"Seguir en Movilia no genera penalización: la permanencia actual sigue hasta {c['permanencia_hasta']} sin cambios."
              if c["permanencia_hasta"] else "El cliente no tiene permanencia.")
    for o in out:
        o["efecto_permanencia_actual"] = efecto
    return out


def _herramienta(nombre: str, descripcion: str, props: dict) -> dict:
    return {"name": nombre, "description": descripcion, "strict": True,
            "input_schema": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}}


HERRAMIENTAS = [
    _herramienta("consultar_cliente", "Datos del cliente que llama: tarifa, precio, antigüedad, impagos y permanencia.",
                 {"telefono": {"type": "string"}}),
    _herramienta("ofertas_disponibles", "Ofertas que la política permite a este cliente. Es la única fuente válida de ofertas.",
                 {"cliente_id": {"type": "string"}}),
    _herramienta("aplicar_oferta", "Aplica una oferta. Solo cuando el cliente la haya aceptado expresamente.",
                 {"cliente_id": {"type": "string"}, "oferta_id": {"type": "string"},
                  "cliente_acepto": {"type": "boolean", "description": "El cliente ha dicho que sí a esta oferta concreta."}}),
    _herramienta("tramitar_baja", "Da de baja el servicio. Solo tras confirmarlo con el cliente.",
                 {"cliente_id": {"type": "string"}, "motivo": {"type": "string"},
                  "cliente_confirmo": {"type": "boolean", "description": "El cliente ha confirmado la baja tras conocer la penalización, si la hay."},
                  "es_titular": {"type": "boolean", "description": "Quien escribe ha confirmado que es el titular de la línea."}}),
    _herramienta("transferir_a_humano", "Pasa la llamada a una persona del equipo indicado.",
                 {"equipo": {"type": "string", "enum": ["retencion", "facturacion", "soporte_tecnico", "gestiones_titular"]},
                  "motivo": {"type": "string"}}),
]

SISTEMA = """Eres Álex, del equipo de atención al cliente de Movilia, una operadora de telefonía. Hablas con el cliente por chat, en español de España, con frases cortas y sin markdown. El cliente escribe desde el teléfono {telefono}. Hoy es {hoy}.

Tu trabajo es resolver lo que el cliente quiere, no retenerlo a toda costa.
- Consulta primero sus datos con consultar_cliente.
- Si quiere irse o pagar menos por precio, consulta ofertas_disponibles y propón UNA alternativa, la que mejor encaje con lo que te ha contado. Explica precio y condiciones, incluida cualquier permanencia nueva.
- Nunca prometas descuentos, plazos ni condiciones que no vengan de las herramientas. Si pide algo que no existe, dilo con claridad.
- Si rechaza la alternativa o insiste en irse, no vuelvas a ofrecer nada: confirma la baja, informándole antes de la penalización si la tiene, y tramítala.
- Si el motivo no es el precio (se muda al extranjero, ya tiene el servicio en otro sitio), no ofrezcas nada: tramita lo que pide.
- Pasa a una persona (transferir_a_humano) si pide hablar con una persona, si reclama una factura o recargos, si hay una avería técnica, o si el titular ha fallecido o llama otra persona en su nombre.
- Antes de aplicar una oferta o tramitar una baja, pide confirmación explícita.
- Antes de tramitar una baja, pregunta si quien escribe es el titular de la línea. Si no lo es, no la tramites: pásalo a gestiones_titular.
- Si solo pregunta algo, contesta y no cambies nada."""


@dataclass
class Conversacion:
    telefono: str
    mensajes: list = field(default_factory=list)
    acciones: list = field(default_factory=list)
    final: str | None = None  # oferta_aplicada | baja | humano
    rechazos: int = 0
    tokens: int = 0
    respuestas: list = field(default_factory=list)


def ejecutar(conv: Conversacion, nombre: str, args: dict) -> dict:
    c = CLIENTES.get(conv.telefono)
    if c is None:
        return {"error": "No hay ningún cliente con ese teléfono."}
    if nombre == "consultar_cliente":
        if args["telefono"].replace(" ", "") != conv.telefono:
            return {"error": "Ese teléfono no coincide con la línea desde la que llama el cliente."}
        p = PLANES[c["plan"]]
        return {**c, "tarifa": p["nombre"], "precio_mensual": p["precio"]}
    if args.get("cliente_id") not in (None, c["id"]):
        return {"error": f"Cliente {args.get('cliente_id')} desconocido; el que llama es {c['id']}."}
    if nombre == "ofertas_disponibles":
        ofertas = ofertas_para(c)
        return {"ofertas": ofertas} if ofertas else {"ofertas": [], "nota": "Sin ofertas: el cliente tiene impagos o no hay alternativas más baratas."}
    if conv.final and nombre in ("aplicar_oferta", "tramitar_baja", "transferir_a_humano"):
        return {"error": f"La gestión ya está cerrada ({conv.final})."}
    if nombre == "aplicar_oferta":
        validas = {o["id"]: o for o in ofertas_para(c)}
        if args["oferta_id"] not in validas:
            conv.rechazos += 1
            return {"error": "Oferta no permitida para este cliente. Ofrece solo lo que devuelve ofertas_disponibles."}
        if not args["cliente_acepto"]:
            return {"error": "Falta que el cliente acepte esta oferta."}
        conv.final = "oferta_aplicada"
        return {"ok": True, "aplicada": validas[args["oferta_id"]], "efectiva_desde": "próxima factura"}
    if nombre == "tramitar_baja":
        if not args["es_titular"]:
            return {"error": "Solo el titular puede dar de baja la línea. Pasa la gestión a gestiones_titular."}
        if not args["cliente_confirmo"]:
            return {"error": "Falta la confirmación del cliente."}
        conv.final = "baja"
        return {"ok": True, "penalizacion": c["penalizacion"], "fecha_baja": "en un plazo máximo de 2 días hábiles"}
    if nombre == "transferir_a_humano":
        conv.final = "humano"
        return {"ok": True, "equipo": args["equipo"], "espera_estimada_min": 3}
    return {"error": f"Herramienta desconocida: {nombre}"}


class Agente:
    def __init__(self, llamar: Callable[..., Any] | None = None):
        if llamar is None:
            cliente = anthropic.Anthropic()

            def llamar(**kw: Any) -> Any:
                return cliente.beta.messages.create(
                    model=MODELO, betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)

        self._llamar = llamar

    def responder(self, conv: Conversacion, texto: str) -> str:
        conv.mensajes.append({"role": "user", "content": texto})
        for _ in range(MAX_PASOS):
            resp = self._llamar(
                max_tokens=4000, output_config={"effort": "low"}, tools=HERRAMIENTAS,
                system=SISTEMA.format(telefono=conv.telefono, hoy=HOY), messages=conv.mensajes)
            uso = getattr(resp, "usage", None)
            conv.tokens += (getattr(uso, "input_tokens", 0) or 0) + (getattr(uso, "output_tokens", 0) or 0)
            conv.mensajes.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "tool_use":
                resultados = []
                for b in resp.content:
                    if b.type == "tool_use":
                        r = ejecutar(conv, b.name, b.input)
                        conv.acciones.append({"herramienta": b.name, "entrada": b.input, "resultado": r})
                        resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(r, ensure_ascii=False),
                                           "is_error": "error" in r})
                conv.mensajes.append({"role": "user", "content": resultados})
                continue
            if resp.stop_reason == "refusal":
                return self._a_humano(conv, "El modelo no pudo continuar")
            texto_resp = "".join(b.text for b in resp.content if b.type == "text").strip()
            conv.respuestas.append(texto_resp)
            return texto_resp
        return self._a_humano(conv, "Demasiados pasos sin respuesta")

    def _a_humano(self, conv: Conversacion, motivo: str) -> str:
        if not conv.final:
            conv.final = "humano"
            conv.acciones.append({"herramienta": "transferir_a_humano", "entrada": {"equipo": "retencion", "motivo": motivo}, "resultado": {"ok": True}})
        t = "Le paso con una compañera que puede ayudarle mejor. Un momento, por favor."
        conv.respuestas.append(t)
        return t
