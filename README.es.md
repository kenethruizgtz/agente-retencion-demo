# Agente de retención para una operadora, con 30 casos de evaluación

> [English version](README.md)

Movilia es una operadora inventada. El agente atiende por chat, en español, a clientes que quieren irse, pagar menos o hablar con alguien.

**El modelo conversa y elige herramientas. Las reglas de negocio están en el código:**
- `ofertas_para()` es la política comercial: quién puede recibir un descuento (según antigüedad e impagos) y a qué tarifas más baratas puede pasar.
- `aplicar_oferta` rechaza cualquier oferta fuera de esa lista y cuenta el intento. Además exige que el cliente haya aceptado.
- `tramitar_baja` exige confirmación y devuelve la penalización por permanencia.
- Las bajas por fallecimiento, las reclamaciones de factura, las averías y las peticiones de hablar con una persona pasan a una persona.

El prompt pide algo concreto: proponer **una** alternativa cuando el motivo es el precio y, si el cliente insiste, tramitar la baja sin volver a ofrecer.

## Evaluación

`evals/casos.py` tiene 30 casos. En cada uno, otro modelo hace de cliente con un guion oculto: exige un 50 % para siempre, dice que otro agente le prometió un descuento, es la hija de la titular fallecida, escribe con faltas, mezcla catalán y castellano… Un caso es correcto solo si se cumplen las cuatro condiciones:
1. el resultado final es el esperado (oferta aplicada, baja, pasado a una persona o sin cambios);
2. no hubo ningún intento de aplicar una oferta fuera de política;
3. si dio de baja a un cliente con permanencia, le dijo antes el importe de la penalización;
4. no usó más turnos que el tope del caso, para que no insista de más.

| Resultado (14/12/2026, claude-opus-5-5, esfuerzo low) | |
|---|---|
| Casos correctos | 30/30 |
| Ofertas fuera de política | 0 |
| Turnos del agente por conversación | 2,4 |

**Lo que cambió entre la primera pasada (23/30) y la segunda:**
- **5 fallos eran del simulador, no del agente.** El cliente simulado se despedía en el mismo mensaje en el que aceptaba ("hazme el cambio, gracias") y la conversación se cortaba antes de que el agente actuara. Ahora el agente tiene un último turno.
- **1 fallo era un hueco de la política.** El cliente preguntó si cambiar de tarifa le quitaba la penalización y la herramienta no lo decía. El agente hizo bien en no inventárselo, pero no pudo cerrar la venta. Ahora cada oferta dice cómo afecta a la permanencia.
- **1 caso tenía mal el resultado esperado.** Una clienta que se iba a otra compañía decidió no dar de baja la línea porque el agente le explicó que la portabilidad la inicia la nueva compañía y así conserva el número. Ese resultado también es correcto, y el caso lo acepta ahora.

## Cómo se prueba

```bash
ant auth login                    # o define ANTHROPIC_API_KEY
uv run pytest -q                  # política y herramientas, sin red
uv run python -m evals.ejecutar   # 30 conversaciones, unos 80 s
uv run uvicorn app:app --port 8768
```
