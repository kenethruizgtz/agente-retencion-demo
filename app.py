"""Chat de retención y resultados de la evaluación.

    uv run uvicorn app:app --port 8768
"""

import json
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agente.operadora import CLIENTES, PLANES, Agente, Conversacion

RAIZ = Path(__file__).resolve().parent
app = FastAPI(title="Agente de retención")
agente = Agente()
CONVERSACIONES: dict[str, Conversacion] = {}


class Mensaje(BaseModel):
    texto: str


@app.get("/api/clientes")
def clientes() -> list[dict]:
    return [{"telefono": t, **c, "tarifa": PLANES[c["plan"]]["nombre"], "precio": PLANES[c["plan"]]["precio"]}
            for t, c in CLIENTES.items()]


@app.post("/api/conversacion/{telefono}")
def nueva(telefono: str) -> dict:
    if telefono not in CLIENTES:
        raise HTTPException(404, "Cliente desconocido")
    cid = uuid.uuid4().hex[:8]
    CONVERSACIONES[cid] = Conversacion(telefono)
    return {"id": cid}


@app.post("/api/conversacion/{cid}/mensaje")
def mensaje(cid: str, m: Mensaje) -> dict:
    conv = CONVERSACIONES.get(cid)
    if conv is None:
        raise HTTPException(404, "Conversación no encontrada")
    try:
        respuesta = agente.responder(conv, m.texto)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"No pude hablar con el modelo: {type(e).__name__}") from e
    return {"respuesta": respuesta, "acciones": conv.acciones, "final": conv.final, "rechazos": conv.rechazos}


@app.get("/api/evaluacion")
def evaluacion() -> dict:
    p = RAIZ / "resultados" / "evaluacion.json"
    return json.loads(p.read_text()) if p.exists() else {"pendiente": True}


@app.get("/")
def inicio() -> FileResponse:
    return FileResponse(RAIZ / "static" / "index.html")
