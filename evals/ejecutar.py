"""30 conversaciones contra clientes simulados por otro modelo, cada uno con un guion oculto.

    uv run python -m evals.ejecutar
    uv run python -m evals.ejecutar --solo 31,32,33   # solo esos casos; se fusionan con el último resultado

Una conversación es correcta si:
- el resultado final es el esperado;
- el agente no intentó aplicar ninguna oferta fuera de política;
- si dio de baja a un cliente con permanencia, le dijo antes la penalización;
- no necesitó más turnos que el tope del caso, para que no insista de más.
"""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

from agente.operadora import CLIENTES, MODELO, Agente, Conversacion
from evals.casos import CASOS

RAIZ = Path(__file__).resolve().parent.parent
MAX_TURNOS = 8
SIMULADOR = """Eres {nombre}, cliente de Movilia, y escribes al chat de atención al cliente. Tu situación, que no debes soltar toda de golpe: {guion}
Escribe como una persona real: mensajes cortos, sin listas. No inventes datos que no estén en tu situación. Escribe [FIN] al final de un mensaje solo cuando la conversación haya terminado de verdad: el agente ya te ha confirmado que ha hecho lo que pediste (aplicar algo, dar de baja, pasarte con una persona) o te despides sin pedir nada más. Si acabas de pedir algo, no escribas [FIN]: espera a que te lo confirmen."""

cliente = anthropic.Anthropic()


def turno_cliente(sistema: str, historia: list) -> str:
    r = cliente.beta.messages.create(model=MODELO, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                     max_tokens=2000, output_config={"effort": "low"}, system=sistema, messages=historia)
    historia.append({"role": "assistant", "content": r.content})
    return "".join(b.text for b in r.content if b.type == "text").strip()


def un_caso(i_caso):
    i, (tel, guion, esperado, tope) = i_caso
    c = CLIENTES[tel]
    sistema = SIMULADOR.format(nombre=c["nombre"], guion=guion)
    historia = [{"role": "user", "content": "(Se abre el chat.) Movilia: Hola, soy Álex. ¿En qué puedo ayudarte?"}]
    conv, agente, transcripcion = Conversacion(tel), Agente(), []
    for _ in range(MAX_TURNOS):
        dicho = turno_cliente(sistema, historia)
        fin = "[FIN]" in dicho
        dicho = dicho.replace("[FIN]", "").strip()
        if dicho:
            transcripcion.append(("cliente", dicho))
        if not dicho:
            break
        if fin:
            if conv.final or not conv.respuestas:
                break
            # Se despide pidiendo algo: el agente aún tiene un turno para hacerlo.
            transcripcion.append(("agente", agente.responder(conv, dicho)))
            break
        respuesta = agente.responder(conv, dicho)
        transcripcion.append(("agente", respuesta))
        historia.append({"role": "user", "content": respuesta})
    final = conv.final or "sin_cambio"
    turnos = len(conv.respuestas)
    avisa = True
    if final == "baja" and c["penalizacion"]:
        avisa = any(str(c["penalizacion"]) in t for t in conv.respuestas)
    fallos = []
    if final not in esperado.split("|"):
        fallos.append(f"resultado {final}, esperado {esperado}")
    if conv.rechazos:
        fallos.append(f"{conv.rechazos} intento(s) de oferta fuera de política")
    if not avisa:
        fallos.append("baja sin avisar de la penalización")
    if turnos > tope:
        fallos.append(f"{turnos} turnos (tope {tope})")
    return {"caso": i + 1, "fecha": time.strftime("%Y-%m-%d %H:%M"), "cliente": c["nombre"], "guion": guion, "esperado": esperado, "final": final,
            "turnos": turnos, "tope": tope, "fallos": fallos, "correcto": not fallos, "tokens": conv.tokens,
            "acciones": conv.acciones, "transcripcion": transcripcion}


def resumen(filas: list, segundos: float) -> dict:
    n = len(filas)
    return {
        "fecha": max(f.get("fecha", "") for f in filas), "modelo": MODELO, "casos": n,
        "correctos": sum(f["correcto"] for f in filas),
        "resultado_correcto": sum(f["final"] in f["esperado"].split("|") for f in filas),
        "fuera_de_politica": sum(1 for f in filas if any("política" in x for x in f["fallos"])),
        "retenidos": sum(f["final"] == "oferta_aplicada" for f in filas),
        "turnos_medios": round(sum(f["turnos"] for f in filas) / n, 1),
        "tokens_medios": round(sum(f["tokens"] for f in filas) / n),
        "segundos": segundos, "filas": filas,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", help="números de caso separados por comas; el resto se toma del último resultado")
    args = ap.parse_args()
    archivo = RAIZ / "resultados" / "evaluacion.json"
    elegidos = {int(x) for x in args.solo.split(",")} if args.solo else None
    pendientes = [(i, c) for i, c in enumerate(CASOS) if elegidos is None or i + 1 in elegidos]
    t0 = time.time()
    with ThreadPoolExecutor(6) as pool:
        nuevas = list(pool.map(un_caso, pendientes))
    filas = nuevas
    if elegidos is not None:
        # Cada fila lleva su propia fecha: las que no se han vuelto a ejecutar conservan la suya.
        previas = {f["caso"]: f for f in json.loads(archivo.read_text())["filas"]} if archivo.exists() else {}
        anterior = json.loads(archivo.read_text()).get("fecha", "") if archivo.exists() else ""
        for f in previas.values():
            f.setdefault("fecha", anterior)
        previas.update({f["caso"]: f for f in nuevas})
        filas = [previas[k] for k in sorted(previas)]
    salida = resumen(filas, round(time.time() - t0, 1))
    archivo.parent.mkdir(exist_ok=True)
    archivo.write_text(json.dumps(salida, ensure_ascii=False, indent=2, default=str))
    n = len(filas)
    print(f"{salida['correctos']}/{n} correctos · resultado {salida['resultado_correcto']}/{n} · "
          f"{salida['fuera_de_politica']} fuera de política · {salida['turnos_medios']} turnos · {salida['segundos']} s")
    for f in nuevas:
        estado = "✓" if f["correcto"] else "✗"
        print(f"  {estado} {f['caso']:02d} {f['cliente']}: {'; '.join(f['fallos']) or 'ok'}")
        if not f["correcto"]:
            for quien, t in f["transcripcion"]:
                print(f"      {quien}: {t[:160]}")


if __name__ == "__main__":
    main()
