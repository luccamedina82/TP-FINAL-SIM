# -*- coding: utf-8 -*-
"""
motor_simulacion.py
====================

Motor de SIMULACION DE EVENTOS DISCRETOS (next-event) para el ejercicio de la
disqueria EDEN (Catedra de Simulacion - UTN FRC).

Idea general (equivalente en codigo del vector de estado manual del Excel):
    - No se avanza el reloj "minuto a minuto" (eso seria time-slicing).
    - Se salta directamente al proximo EVENTO mas cercano en el tiempo.
    - En cada evento se recalcula el estado del sistema y se guarda una fila
      del vector de estado.

Eventos posibles:
    - Llegada .............. llega un cliente nuevo al subsuelo.
    - Fin_Cajero{k} ........ el cajero k termina de atender a su cliente.
    - Fin_Mira ............. un cliente "Miron" termina de mirar y se va.
    - Fin_Escucha .......... un cliente termina de escuchar el disco en la cabina.

Estados de un cliente:
    Mirando | En Cola | En Cajero{k} | Escuchando | Finalizado

IMPORTANTE: el motor es 100% GENERICO respecto de los parametros del enunciado
(medias, porcentajes, tiempos, cantidad de cajeros). Todos se reciben como
argumentos de `simular`; no hay nada hardcodeado adentro.
"""

import math
import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
#  GENERADORES DE RND
# ---------------------------------------------------------------------------
# La catedra pide 5 flujos INDEPENDIENTES de numeros pseudoaleatorios, uno por
# cada decision del modelo. NUNCA se reutiliza un RND entre generadores
# distintos: cada uno consume su propio stream.
#
#   1. RND Llegada        -> tiempo entre llegadas (exponencial)
#   2. RND Tipo Cliente   -> Miron / Consulta
#   3. RND SubTipo        -> Sabe / Escuchar  [1ra vez en cajero]
#   4. RND Tiempo Escucha -> U(min, max)  [solo si Escuchar]
#   5. RND Post-Escucha   -> Compra / No compra
#
# Los cajeros NUNCA usan RND (atienden un tiempo fijo).
# ---------------------------------------------------------------------------

STREAM_LLEGADA = 0
STREAM_TIPO = 1
STREAM_SUBTIPO = 2
STREAM_ESCUCHA = 3
STREAM_POST = 4

# Cantidad inicial de "slots" de cliente en el vector de estado. Igual que en
# el Excel manual, se arranca con una cantidad fija de bloques reutilizables y,
# si en algun momento todos estan ocupados a la vez, se agregan mas sobre la
# marcha (ver asignar_slot).
SLOTS_INICIALES = 10


class FuenteRND:
    """
    Envuelve los 5 flujos de RND.

    - Si se pasa una `semilla`, cada stream es un generador numpy independiente
      derivado de esa semilla (reproducible y sin correlacion entre streams).
    - Si se pasan `rnds_manual` (dict con listas por stream), se consumen esos
      numeros "a mano" en orden, tal como se hace al reproducir un calculo de
      parcial. Cuando se agotan los manuales, se cae al generador numpy.
    """

    def __init__(self, semilla=None, rnds_manual=None):
        seed_seq = np.random.SeedSequence(semilla)
        self._gens = [np.random.default_rng(s) for s in seed_seq.spawn(5)]
        self._manual = rnds_manual or {}
        self._idx_manual = {k: 0 for k in self._manual}

    def _siguiente(self, stream):
        """Devuelve el proximo RND del stream indicado (manual o generado)."""
        if stream in self._manual:
            i = self._idx_manual[stream]
            lista = self._manual[stream]
            if i < len(lista):
                self._idx_manual[stream] = i + 1
                return float(lista[i])
        return float(self._gens[stream].random())

    # --- Un metodo por cada decision del modelo (legibilidad didactica) ---

    def rnd_llegada(self):
        return self._siguiente(STREAM_LLEGADA)

    def rnd_tipo(self):
        return self._siguiente(STREAM_TIPO)

    def rnd_subtipo(self):
        return self._siguiente(STREAM_SUBTIPO)

    def rnd_escucha(self):
        return self._siguiente(STREAM_ESCUCHA)

    def rnd_post(self):
        return self._siguiente(STREAM_POST)


# ---------------------------------------------------------------------------
#  FORMULAS DE LAS VARIABLES ALEATORIAS (parametrizadas)
# ---------------------------------------------------------------------------

def tiempo_entre_llegadas(rnd, media):
    """Exponencial negativa de la media dada.  t = -media * ln(1 - RND)."""
    return -media * math.log(1.0 - rnd)


def tiempo_escucha(rnd, minimo, maximo):
    """Uniforme U(minimo, maximo).  t = minimo + (maximo - minimo)*RND."""
    return minimo + (maximo - minimo) * rnd


# ---------------------------------------------------------------------------
#  MOTOR PRINCIPAL
# ---------------------------------------------------------------------------

def simular(
    semilla=None,
    max_eventos=None,
    max_minutos=None,
    rnds_manual=None,
    # --- Parametros del enunciado (defaults = valores originales EDEN) ---
    media_llegadas=2.0,      # media de la exponencial de llegadas (min)
    pct_miron=0.20,          # % de clientes que solo miran discos
    dur_mirar=3.0,           # tiempo fijo de "mirar discos" (min)
    pct_sabe=0.40,           # % de los que consultan que ya sabe que comprar
    escucha_min=3.0,         # minimo de la U de tiempo de escucha (min)
    escucha_max=5.0,         # maximo de la U de tiempo de escucha (min)
    pct_compra=0.30,         # % que compra tras escuchar
    tiempo_cajero=2.0,       # tiempo fijo de atencion de cada cajero (min)
    num_cajeros=2,           # cantidad de cajeros (cola unica compartida)
):
    """
    Corre la simulacion de eventos discretos.

    Parametros de corte (al menos uno):
        max_eventos  -> cantidad maxima de filas del vector de estado.
        max_minutos  -> reloj maximo de simulacion (en minutos).

    Todos los parametros del enunciado son configurables (ver firma). El motor
    soporta N cajeros genericos con UNA cola unica compartida.

    Devuelve un dict con:
        'vector'      -> DataFrame con el vector de estado (una fila por evento).
        'stats'       -> dict con los indicadores finales para los KPI.
        'clientes'    -> lista final de clientes (para inspeccion/debug).
        'num_cajeros' -> cantidad de cajeros usada (para la UI).
    """
    if max_eventos is None and max_minutos is None:
        max_eventos = 300  # valor por defecto razonable

    num_cajeros = int(num_cajeros)
    if num_cajeros < 1:
        num_cajeros = 1

    fuente = FuenteRND(semilla=semilla, rnds_manual=rnds_manual)

    # -----------------------------------------------------------------------
    #  VARIABLES DE ESTADO DEL SISTEMA
    # -----------------------------------------------------------------------
    reloj = 0.0

    # --- Cajeros --- (lista generica de N cajeros; atencion fija, sin RND)
    # Cada cajero es un dict con su propio estado y acumulador de ocupacion.
    cajeros = [
        {
            "estado": "Libre",   # "Libre" | "Ocupado"
            "fin": None,          # reloj en que termina la atencion (None si libre)
            "cliente": None,      # id del cliente que esta siendo atendido
            "ini_ocup": None,     # reloj en que paso a Ocupado (acumulacion async)
            "acum": 0.0,          # tiempo total ocupado (asincrono)
        }
        for _ in range(num_cajeros)
    ]

    # --- Cola UNICA para TODOS los cajeros (FIFO) ---
    cola = []                # lista de ids de clientes esperando
    cola_maxima = 0

    # --- Acumuladores globales ---
    acum_espera = 0.0        # suma de tiempos de espera en cola
    cant_accesos = 0         # cantidad de veces que ALGUIEN accedio a un cajero
    cant_atendidos = 0       # cantidad de atenciones COMPLETADAS en cajero

    # --- Clientes activos --- (lista dinamica de diccionarios)
    clientes = []            # todos los clientes creados
    proximo_id = 1

    # --- Slots de cliente para el vector de estado ---
    # Igual que en el Excel manual: cada "slot" es un bloque de columnas
    # ("Cliente 1", "Cliente 2", ...) que se REUTILIZA. Un slot guarda el id
    # del cliente que lo ocupa (o None si esta vacio). Cuando un cliente entra,
    # se le asigna el PRIMER slot vacio o cuyo ocupante ya este "Finalizado".
    slots = [None] * SLOTS_INICIALES

    # Primera llegada: se agenda arrancando el reloj en 0.
    rnd_ini = fuente.rnd_llegada()
    prox_llegada = reloj + tiempo_entre_llegadas(rnd_ini, media_llegadas)

    vector = []              # filas del vector de estado
    n_evento = 0

    # -----------------------------------------------------------------------
    #  FUNCIONES AUXILIARES INTERNAS
    #  (definidas dentro para compartir el estado por closure, como en el Excel)
    # -----------------------------------------------------------------------

    def nuevo_cliente(tipo):
        """Crea un cliente nuevo, lo agrega a la lista y le asigna un slot."""
        nonlocal proximo_id
        c = {
            "id": proximo_id,
            "tipo": tipo,          # "Miron" | "Consulta"
            "subtipo": None,       # "Sabe" | "Escuchar" (solo Consulta)
            "estado": None,        # ver estados posibles arriba
            "ya_escucho": False,   # True una vez que uso la cabina
            "hora_inicio_espera": None,  # reloj en que entro a la cola
            "fin_mira": None,      # reloj de fin de "Mirando"
            "fin_escucha": None,   # reloj de fin de "Escuchando"
            "slot": None,          # indice del slot/bloque asignado en el vector
        }
        clientes.append(c)
        proximo_id += 1
        asignar_slot(c)
        return c

    def asignar_slot(cliente):
        """
        Asigna al cliente el PRIMER slot disponible: uno vacio (None) o cuyo
        ocupante actual ya este "Finalizado" (slot reciclado). Si no hay
        ninguno libre, se agrega un slot nuevo al final.
        """
        for i in range(len(slots)):
            cid = slots[i]
            if cid is None:
                slots[i] = cliente["id"]
                cliente["slot"] = i
                return
            ocupante = buscar(cid)
            if ocupante is not None and ocupante["estado"] == "Finalizado":
                slots[i] = cliente["id"]
                cliente["slot"] = i
                return
        slots.append(cliente["id"])
        cliente["slot"] = len(slots) - 1

    def buscar(cid):
        """Devuelve el cliente por id."""
        for c in clientes:
            if c["id"] == cid:
                return c
        return None

    def asignar_a_cajero(cliente, ahora):
        """
        Intenta poner al cliente en un cajero libre.
        Regla de desempate de la catedra: si varios estan libres, se elige el
        de MENOR indice (o sea, el Cajero 1 tiene prioridad, luego el 2, etc.).
        Si ninguno esta libre, el cliente entra a la cola UNICA.

        Devuelve el indice del cajero asignado, o None si quedo encolado.
        Contabiliza espera y acceso al momento del acceso.
        """
        nonlocal cola_maxima, acum_espera, cant_accesos

        # Si el cliente todavia no marco su hora de inicio de espera, es ahora
        # (sirve para clientes que llegan directo sin haber estado en cola).
        if cliente["hora_inicio_espera"] is None:
            cliente["hora_inicio_espera"] = ahora

        # Buscar el primer cajero libre (menor indice => desempate Cajero 1).
        idx_libre = None
        for i, cj in enumerate(cajeros):
            if cj["estado"] == "Libre":
                idx_libre = i
                break

        if idx_libre is None:
            # Todos ocupados -> a la cola unica (FIFO).
            cliente["estado"] = "En Cola"
            cola.append(cliente["id"])
            cola_maxima = max(cola_maxima, len(cola))
            return None

        # --- Hay cajero libre: el cliente ACCEDE ahora ---
        # La espera en cola se contabiliza RECIEN al acceder al cajero.
        espera = ahora - cliente["hora_inicio_espera"]
        acum_espera += espera
        cant_accesos += 1

        # Si es un Consulta que accede por PRIMERA vez, recien aca se define
        # su subtipo (Sabe / Escuchar).
        if cliente["tipo"] == "Consulta" and cliente["subtipo"] is None:
            r = fuente.rnd_subtipo()
            cliente["subtipo"] = "Sabe" if r < pct_sabe else "Escuchar"
            cliente["_rnd_subtipo"] = r  # se guarda para auditar en la fila

        # Ocupar el cajero elegido (atencion siempre de `tiempo_cajero` min).
        cj = cajeros[idx_libre]
        cj["estado"] = "Ocupado"
        cj["cliente"] = cliente["id"]
        cj["fin"] = ahora + tiempo_cajero
        cj["ini_ocup"] = ahora
        cliente["estado"] = f"En Cajero{idx_libre + 1}"
        return idx_libre

    def liberar_cajero(idx, ahora):
        """
        Libera el cajero `idx` (acumula su ocupacion ASINCRONA) y, si hay gente
        en la cola, toma al proximo cliente (FIFO) y lo hace acceder ya mismo.
        """
        cj = cajeros[idx]
        # Acumulacion ASINCRONA: solo aca (Ocupado -> Libre) se suma el tramo.
        cj["acum"] += ahora - cj["ini_ocup"]
        cj["estado"] = "Libre"
        cj["fin"] = None
        cj["cliente"] = None
        cj["ini_ocup"] = None

        # Si hay cola, el proximo pasa DIRECTO a un cajero (este que se libero
        # u otro, pero por construccion este quedo libre y es el de menor indice
        # disponible tras la liberacion).
        if cola:
            sig_id = cola.pop(0)
            sig = buscar(sig_id)
            asignar_a_cajero(sig, ahora)

    def registrar_fila(evento, extras):
        """Guarda una fila del vector de estado con el snapshot actual."""
        nonlocal n_evento
        n_evento += 1
        fila = {
            "n_evento": n_evento,
            "evento": evento,
            "reloj": round(reloj, 4),
            # RND / auxiliares del evento (columnas para auditar a mano):
            "rnd_llegada": extras.get("rnd_llegada"),
            "prox_llegada": round(prox_llegada, 4),
            "rnd_tipo": extras.get("rnd_tipo"),
            "tipo_cliente": extras.get("tipo_cliente"),
            "rnd_subtipo": extras.get("rnd_subtipo"),
            "subtipo": extras.get("subtipo"),
            "rnd_escucha": extras.get("rnd_escucha"),
            "tiempo_escucha": extras.get("tiempo_escucha"),
            "rnd_post": extras.get("rnd_post"),
            "decision_post": extras.get("decision_post"),
        }
        # --- Estado de CADA cajero (columnas dinamicas segun num_cajeros) ---
        for k, cj in enumerate(cajeros):
            fila[f"estado_cajero{k + 1}"] = cj["estado"]
            fila[f"fin_atencion_cajero{k + 1}"] = (
                None if cj["fin"] is None else round(cj["fin"], 4)
            )
        # --- Cola ---
        fila["cola_actual"] = len(cola)
        fila["cola_maxima_historica"] = cola_maxima
        # --- Acumuladores de ocupacion (uno por cajero) ---
        for k, cj in enumerate(cajeros):
            fila[f"acum_ocup_cajero{k + 1}"] = round(cj["acum"], 4)
        # --- Acumuladores globales ---
        fila["cant_clientes_atendidos"] = cant_atendidos
        fila["acum_tiempo_espera"] = round(acum_espera, 4)
        fila["cant_accesos_cajero"] = cant_accesos

        # --- Bloque de columnas POR CADA SLOT DE CLIENTE ---
        # Se toma una "foto" del estado actual de cada slot. Como el estado de
        # cada cliente persiste entre eventos, esto reproduce exactamente el
        # "copiar hacia abajo" del Excel: el bloque del cliente que cambio en
        # este evento aparece actualizado, y los demas se arrastran igual.
        for i, cid in enumerate(slots):
            prefijo = f"Cliente {i + 1}"
            if cid is None:
                fila[f"{prefijo} - Estado"] = ""
                fila[f"{prefijo} - Tipo"] = ""
                fila[f"{prefijo} - SubTipo"] = ""
                fila[f"{prefijo} - Hora Inicio Espera"] = ""
            else:
                c = buscar(cid)
                fila[f"{prefijo} - Estado"] = c["estado"]
                fila[f"{prefijo} - Tipo"] = c["tipo"]
                fila[f"{prefijo} - SubTipo"] = c["subtipo"] if c["subtipo"] else "N/A"
                if c["estado"] == "En Cola" and c["hora_inicio_espera"] is not None:
                    fila[f"{prefijo} - Hora Inicio Espera"] = round(c["hora_inicio_espera"], 4)
                else:
                    fila[f"{prefijo} - Hora Inicio Espera"] = ""

        vector.append(fila)

    # -----------------------------------------------------------------------
    #  BUCLE PRINCIPAL DE EVENTOS
    # -----------------------------------------------------------------------
    while True:
        if max_eventos is not None and n_evento >= max_eventos:
            break

        # --- Armar la lista de eventos CANDIDATOS y elegir el mas cercano ---
        # Cada candidato: (tiempo, prioridad, tipo_evento, dato)
        #   - Para Fin_Cajero{k}, `dato` es el indice del cajero.
        #   - Para Fin_Escucha / Fin_Mira, `dato` es el id del cliente.
        # La prioridad desempata reloj iguales: fines de cajero primero (por
        # indice), luego escucha, luego mira, y por ultimo la llegada.
        candidatos = []
        for k, cj in enumerate(cajeros):
            if cj["fin"] is not None:
                candidatos.append((cj["fin"], k, f"Fin_Cajero{k + 1}", k))
        for c in clientes:
            if c["estado"] == "Escuchando":
                candidatos.append((c["fin_escucha"], num_cajeros, "Fin_Escucha", c["id"]))
            elif c["estado"] == "Mirando":
                candidatos.append((c["fin_mira"], num_cajeros + 1, "Fin_Mira", c["id"]))
        candidatos.append((prox_llegada, num_cajeros + 2, "Llegada", None))

        candidatos.sort(key=lambda x: (x[0], x[1]))
        t_evento, _, tipo_evento, dato = candidatos[0]

        # Corte por minutos: si el proximo evento supera el limite, terminamos.
        if max_minutos is not None and t_evento > max_minutos:
            break

        reloj = t_evento
        extras = {}

        # -------------------------------------------------------------------
        #  DESPACHO DEL EVENTO
        # -------------------------------------------------------------------
        if tipo_evento == "Llegada":
            # 1) Agendar la PROXIMA llegada.
            r_lleg = fuente.rnd_llegada()
            prox_llegada = reloj + tiempo_entre_llegadas(r_lleg, media_llegadas)
            extras["rnd_llegada"] = round(r_lleg, 4)

            # 2) Determinar el tipo del cliente que acaba de llegar.
            r_tipo = fuente.rnd_tipo()
            extras["rnd_tipo"] = round(r_tipo, 4)
            if r_tipo < pct_miron:
                # Miron: solo mira `dur_mirar` min fijos y se va.
                c = nuevo_cliente("Miron")
                c["estado"] = "Mirando"
                c["fin_mira"] = reloj + dur_mirar
                extras["tipo_cliente"] = "Miron"
            else:
                # Consulta: necesita atencion de cajero.
                c = nuevo_cliente("Consulta")
                extras["tipo_cliente"] = "Consulta"
                asignar_a_cajero(c, reloj)
                if "_rnd_subtipo" in c:
                    extras["rnd_subtipo"] = round(c["_rnd_subtipo"], 4)
                    extras["subtipo"] = c["subtipo"]

        elif tipo_evento.startswith("Fin_Cajero"):
            idx = dato
            cid = cajeros[idx]["cliente"]
            c = buscar(cid)
            cant_atendidos += 1  # se completo una atencion en cajero

            # Que hace el cliente segun por que vino:
            if c["tipo"] == "Consulta" and c["subtipo"] == "Escuchar" \
                    and not c["ya_escucho"]:
                # Vino a PEDIR el disco. El cajero se lo entrega y el cliente
                # va a la cabina a escuchar.
                r_esc = fuente.rnd_escucha()
                dur = tiempo_escucha(r_esc, escucha_min, escucha_max)
                c["ya_escucho"] = True
                c["estado"] = "Escuchando"
                c["fin_escucha"] = reloj + dur
                extras["rnd_escucha"] = round(r_esc, 4)
                extras["tiempo_escucha"] = round(dur, 4)
            else:
                # Sabe (pago directo) o vuelve de escuchar (pago final): se va.
                c["estado"] = "Finalizado"

            # Liberar el cajero (acumula ocupacion async + toma proximo de cola).
            liberar_cajero(idx, reloj)

        elif tipo_evento == "Fin_Escucha":
            c = buscar(dato)
            c["fin_escucha"] = None
            r_post = fuente.rnd_post()
            extras["rnd_post"] = round(r_post, 4)
            if r_post < pct_compra:
                # Decide comprarlo -> vuelve a la MISMA cola unica a pagar.
                extras["decision_post"] = "Compra"
                c["hora_inicio_espera"] = None  # se reinicia para la nueva espera
                asignar_a_cajero(c, reloj)
            else:
                # Lo deja en el mostrador y se retira sin volver a la cola.
                extras["decision_post"] = "No compra"
                c["estado"] = "Finalizado"

        elif tipo_evento == "Fin_Mira":
            c = buscar(dato)
            c["fin_mira"] = None
            c["estado"] = "Finalizado"

        registrar_fila(tipo_evento, extras)

    # -----------------------------------------------------------------------
    #  CIERRE: saldar la ocupacion de cajeros que quedaron ocupados.
    # -----------------------------------------------------------------------
    # Como la ocupacion es asincrona, si un cajero quedo Ocupado al terminar la
    # simulacion hay que sumarle el tramo pendiente hasta el reloj final.
    for cj in cajeros:
        if cj["estado"] == "Ocupado" and cj["ini_ocup"] is not None:
            cj["acum"] += reloj - cj["ini_ocup"]

    # Rellenar en blanco los slots agregados tarde para uniformar el ancho.
    total_slots = len(slots)
    subcampos = ["Estado", "Tipo", "SubTipo", "Hora Inicio Espera"]
    for fila in vector:
        for i in range(total_slots):
            for sc in subcampos:
                clave = f"Cliente {i + 1} - {sc}"
                if clave not in fila:
                    fila[clave] = ""

    # -----------------------------------------------------------------------
    #  INDICADORES FINALES (KPI)
    # -----------------------------------------------------------------------
    reloj_final = reloj if reloj > 0 else 1.0  # evitar division por cero
    espera_prom = acum_espera / cant_accesos if cant_accesos > 0 else 0.0

    stats = {
        "reloj_final": round(reloj_final, 4),
        "cola_maxima": cola_maxima,
        "cant_atendidos": cant_atendidos,
        "cant_accesos": cant_accesos,
        "espera_promedio": round(espera_prom, 4),
        "num_cajeros": num_cajeros,
    }
    # Ocupacion (% y minutos) por cada cajero.
    stats["pct_ocup"] = []
    stats["acum_ocup"] = []
    for k, cj in enumerate(cajeros):
        pct = 100.0 * cj["acum"] / reloj_final
        stats["pct_ocup"].append(round(pct, 2))
        stats["acum_ocup"].append(round(cj["acum"], 4))
        # Tambien como claves individuales (compatibilidad / lectura directa).
        stats[f"pct_ocup_cajero{k + 1}"] = round(pct, 2)
        stats[f"acum_ocup_cajero{k + 1}"] = round(cj["acum"], 4)

    return {
        "vector": pd.DataFrame(vector),
        "stats": stats,
        "clientes": clientes,
        "num_cajeros": num_cajeros,
    }


# ---------------------------------------------------------------------------
#  Prueba rapida por consola (no se usa en Streamlit).
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    res = simular(semilla=42, max_eventos=200)
    print(res["vector"].tail(5).to_string())
    print("\n--- STATS ---")
    for k, v in res["stats"].items():
        print(f"{k}: {v}")
