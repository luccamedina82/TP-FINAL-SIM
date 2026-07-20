# -*- coding: utf-8 -*-
"""
dashboard.py
============

App de Streamlit para el simulador de eventos discretos de la disqueria EDEN
(Catedra de Simulacion - UTN FRC).

Se corre con:
        streamlit run dashboard.py

Muestra:
    1. Panel de configuracion (sidebar): semilla / RND manual, corte, boton.
    2. Vector de estado completo (con las RND en columnas para auditar a mano).
    3. KPIs (st.metric).
    4. Grafico de evolucion de la cola en el tiempo (+ linea de cola maxima).
    5. Grafico tipo Gantt de ocupacion de Cajero 1 y Cajero 2.
    6. Conclusion automatica respondiendo las dos preguntas del enunciado.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st

from motor_simulacion import simular, STREAM_LLEGADA, STREAM_TIPO, \
    STREAM_SUBTIPO, STREAM_ESCUCHA, STREAM_POST


st.set_page_config(page_title="Simulador EDEN", layout="wide")

st.title("🎵 Simulador de eventos discretos — Disqueria EDEN")
st.caption("Catedra de Simulacion — UTN FRC · Simulacion por proximo evento (next-event)")


# ---------------------------------------------------------------------------
#  SIDEBAR: panel de configuracion
# ---------------------------------------------------------------------------
st.sidebar.header("⚙️ Configuracion")

modo_rnd = st.sidebar.radio(
    "Fuente de numeros aleatorios",
    ["Semilla aleatoria", "RND manual (auditar a mano)"],
    help="La semilla reproduce siempre la misma corrida. El modo manual "
         "permite cargar los RND de un calculo hecho a mano.",
)

semilla = None
rnds_manual = None

if modo_rnd == "Semilla aleatoria":
    semilla = st.sidebar.number_input(
        "Semilla", min_value=0, max_value=999999, value=42, step=1
    )
else:
    st.sidebar.markdown(
        "Ingresa los RND separados por coma para cada flujo. "
        "Cuando se agoten, se completa con la semilla."
    )
    semilla = st.sidebar.number_input(
        "Semilla de respaldo", min_value=0, max_value=999999, value=42, step=1
    )

    def _parse(txt):
        """Convierte '0.1, 0.5' en [0.1, 0.5]; ignora entradas invalidas."""
        vals = []
        for tok in txt.split(","):
            tok = tok.strip()
            if tok:
                try:
                    vals.append(float(tok))
                except ValueError:
                    pass
        return vals

    txt_lleg = st.sidebar.text_area("RND Llegada", "")
    txt_tipo = st.sidebar.text_area("RND Tipo Cliente", "")
    txt_sub = st.sidebar.text_area("RND SubTipo", "")
    txt_esc = st.sidebar.text_area("RND Tiempo Escucha", "")
    txt_post = st.sidebar.text_area("RND Post-Escucha", "")

    rnds_manual = {}
    if _parse(txt_lleg):
        rnds_manual[STREAM_LLEGADA] = _parse(txt_lleg)
    if _parse(txt_tipo):
        rnds_manual[STREAM_TIPO] = _parse(txt_tipo)
    if _parse(txt_sub):
        rnds_manual[STREAM_SUBTIPO] = _parse(txt_sub)
    if _parse(txt_esc):
        rnds_manual[STREAM_ESCUCHA] = _parse(txt_esc)
    if _parse(txt_post):
        rnds_manual[STREAM_POST] = _parse(txt_post)

st.sidebar.divider()

# ---------------------------------------------------------------------------
#  Parametros del enunciado (todos editables; defaults = EDEN original)
# ---------------------------------------------------------------------------
st.sidebar.header("🎛️ Parametros del modelo")

num_cajeros = st.sidebar.number_input(
    "Cantidad de cajeros", min_value=1, max_value=10, value=2, step=1,
    help="El motor soporta N cajeros con una unica cola compartida. "
         "Sirve para responder '¿y si agrego un tercer cajero?'.",
)
tiempo_cajero = st.sidebar.number_input(
    "Tiempo de atencion por cajero (min)", min_value=0.1, value=2.0, step=0.5,
)
media_llegadas = st.sidebar.number_input(
    "Media llegadas — exponencial (min)", min_value=0.1, value=2.0, step=0.5,
)

with st.sidebar.expander("Tipos de cliente y probabilidades", expanded=False):
    pct_miron = st.slider(
        "% que solo mira discos", 0.0, 1.0, 0.20, 0.05,
        help="El resto (1 - este valor) va a consultar a los cajeros.",
    )
    dur_mirar = st.number_input(
        "Duracion de 'mirar discos' (min)", min_value=0.1, value=3.0, step=0.5,
    )
    pct_sabe = st.slider(
        "% de los que consultan que YA sabe que comprar", 0.0, 1.0, 0.40, 0.05,
        help="El resto quiere escuchar el disco en cabina antes de decidir.",
    )
    esc_min, esc_max = st.slider(
        "Tiempo de escucha — Uniforme (min)", 0.0, 20.0, (3.0, 5.0), 0.5,
    )
    pct_compra = st.slider(
        "% que compra tras escuchar", 0.0, 1.0, 0.30, 0.05,
        help="El resto deja el disco en el mostrador y se va sin volver a la cola.",
    )

st.sidebar.divider()

tipo_corte = st.sidebar.radio(
    "Criterio de corte",
    ["Cantidad de eventos", "Minutos simulados"],
)

max_eventos = None
max_minutos = None
if tipo_corte == "Cantidad de eventos":
    max_eventos = st.sidebar.number_input(
        "Cantidad de eventos", min_value=1, max_value=100000, value=300, step=10
    )
else:
    max_minutos = st.sidebar.number_input(
        "Minutos a simular", min_value=1.0, max_value=100000.0, value=480.0, step=10.0
    )

umbral_ocup = st.sidebar.slider(
    "Umbral de ocupacion 'alta' (%)",
    min_value=50, max_value=95, value=85, step=5,
    help="Por encima de este umbral se considera que hara falta otro cajero.",
)

correr = st.sidebar.button("▶️ Correr simulacion", type="primary", use_container_width=True)


# ---------------------------------------------------------------------------
#  Se guarda el resultado en session_state para no re-simular en cada re-render.
# ---------------------------------------------------------------------------
if correr:
    st.session_state["resultado"] = simular(
        semilla=int(semilla),
        max_eventos=int(max_eventos) if max_eventos is not None else None,
        max_minutos=float(max_minutos) if max_minutos is not None else None,
        rnds_manual=rnds_manual,
        # --- Parametros del enunciado tomados del sidebar ---
        media_llegadas=float(media_llegadas),
        pct_miron=float(pct_miron),
        dur_mirar=float(dur_mirar),
        pct_sabe=float(pct_sabe),
        escucha_min=float(esc_min),
        escucha_max=float(esc_max),
        pct_compra=float(pct_compra),
        tiempo_cajero=float(tiempo_cajero),
        num_cajeros=int(num_cajeros),
    )

if "resultado" not in st.session_state:
    st.info("Configura los parametros en la barra lateral y presiona "
            "**Correr simulacion**.")
    st.stop()

resultado = st.session_state["resultado"]
df = resultado["vector"]
stats = resultado["stats"]
n_caj = resultado["num_cajeros"]


# ---------------------------------------------------------------------------
#  KPIs (st.metric)
# ---------------------------------------------------------------------------
st.subheader("📊 Indicadores principales")

# Una metrica de ocupacion por cada cajero + 3 metricas globales.
cols = st.columns(n_caj + 3)
for k in range(n_caj):
    cols[k].metric(f"% Ocup. Cajero {k + 1}", f"{stats['pct_ocup'][k]:.1f}%")
cols[n_caj].metric("Cola maxima", stats["cola_maxima"])
cols[n_caj + 1].metric("Clientes atendidos", stats["cant_atendidos"])
cols[n_caj + 2].metric("Espera prom. (min)", f"{stats['espera_promedio']:.2f}")


# ---------------------------------------------------------------------------
#  Grafico 1: evolucion de la cola en el tiempo
# ---------------------------------------------------------------------------
st.subheader("📈 Evolucion de la cola en el tiempo")

fig_cola = go.Figure()
fig_cola.add_trace(go.Scatter(
    x=df["reloj"],
    y=df["cola_actual"],
    mode="lines",
    line_shape="hv",            # escalonado: la cola cambia por saltos
    name="Cola actual",
    line=dict(color="#2563eb"),
))
# Linea horizontal marcando la cola maxima alcanzada.
fig_cola.add_hline(
    y=stats["cola_maxima"],
    line_dash="dash",
    line_color="#dc2626",
    annotation_text=f"Cola maxima = {stats['cola_maxima']}",
    annotation_position="top left",
)
fig_cola.update_layout(
    xaxis_title="Reloj (min)",
    yaxis_title="Clientes en cola",
    height=400,
    margin=dict(l=40, r=20, t=30, b=40),
)
st.plotly_chart(fig_cola, use_container_width=True)


# ---------------------------------------------------------------------------
#  Grafico 2: Gantt de ocupacion de cajeros
# ---------------------------------------------------------------------------
# Se reconstruyen los tramos "Ocupado" de cada cajero recorriendo el vector de
# estado: cada vez que un cajero pasa de Libre->Ocupado se abre un tramo, y al
# pasar Ocupado->Libre se cierra.
st.subheader("🗂️ Ocupacion de los cajeros (Gantt)")

def tramos_ocupacion(df, col_estado, col_fin, nombre):
    """Devuelve lista de dicts {Cajero, Inicio, Fin} con los periodos ocupados."""
    tramos = []
    abierto = None  # reloj de inicio del tramo ocupado actual
    prev = "Libre"
    for _, fila in df.iterrows():
        est = fila[col_estado]
        if prev == "Libre" and est == "Ocupado":
            abierto = fila["reloj"]
        elif prev == "Ocupado" and est == "Libre":
            if abierto is not None:
                tramos.append({"Cajero": nombre, "Inicio": abierto, "Fin": fila["reloj"]})
                abierto = None
        prev = est
    # Si quedo un tramo abierto al final, se cierra con el ultimo fin conocido.
    if abierto is not None:
        fin = df.iloc[-1][col_fin]
        fin = fin if pd.notna(fin) else df.iloc[-1]["reloj"]
        tramos.append({"Cajero": nombre, "Inicio": abierto, "Fin": fin})
    return tramos

# Se recorren TODOS los cajeros (num_cajeros dinamico).
tramos = []
for k in range(n_caj):
    tramos += tramos_ocupacion(
        df, f"estado_cajero{k + 1}", f"fin_atencion_cajero{k + 1}",
        f"Cajero {k + 1}",
    )

if tramos:
    df_g = pd.DataFrame(tramos)
    # px.timeline necesita fechas: se mapean los minutos sobre una fecha base.
    base = pd.Timestamp("2000-01-01")
    df_g["t_inicio"] = base + pd.to_timedelta(df_g["Inicio"], unit="m")
    df_g["t_fin"] = base + pd.to_timedelta(df_g["Fin"], unit="m")

    fig_gantt = px.timeline(
        df_g,
        x_start="t_inicio",
        x_end="t_fin",
        y="Cajero",
        color="Cajero",
    )
    fig_gantt.update_yaxes(autorange="reversed")
    fig_gantt.update_layout(
        height=300,
        xaxis_title="Tiempo (min desde el inicio)",
        margin=dict(l=40, r=20, t=30, b=40),
        showlegend=False,
    )
    # Reetiquetar el eje X en minutos relativos en vez de fechas.
    fig_gantt.update_xaxes(
        tickformat="%M:%S",
    )
    st.plotly_chart(fig_gantt, use_container_width=True)
    st.caption("Cada barra es un periodo en que el cajero estuvo atendiendo "
               "(Ocupado). El eje X esta en minutos desde el inicio de la corrida.")
else:
    st.write("No hubo periodos de ocupacion registrados.")


# ---------------------------------------------------------------------------
#  Vector de estado completo
# ---------------------------------------------------------------------------
st.subheader("🧾 Vector de estado (evento por evento)")
st.caption("Las RND usadas quedan en columnas separadas para poder auditar a "
           "mano cualquier evento, como en los parciales de la catedra.")
st.dataframe(df, use_container_width=True, height=420)


# ---------------------------------------------------------------------------
#  Conclusion automatica (responde las dos preguntas del enunciado)
# ---------------------------------------------------------------------------
st.subheader("✅ Conclusiones")

pcts = stats["pct_ocup"]            # lista de % por cajero
pct_prom = sum(pcts) / len(pcts)    # ocupacion promedio de todos los cajeros
algun_saturado = any(p >= umbral_ocup for p in pcts)

# Pregunta 1: ¿hacen falta mas cajeros?
if pct_prom >= umbral_ocup:
    veredicto = (
        f"**SI harian falta mas cajeros.** La ocupacion promedio de los "
        f"{n_caj} cajeros es **{pct_prom:.1f}%**, por encima del umbral "
        f"configurado ({umbral_ocup}%). El sistema esta saturado."
    )
elif algun_saturado:
    veredicto = (
        f"**Posible cuello de botella.** La ocupacion promedio es "
        f"**{pct_prom:.1f}%**, pero al menos un cajero supera el umbral "
        f"({umbral_ocup}%). Conviene revisar el balanceo de la cola."
    )
else:
    veredicto = (
        f"**NO harian falta mas cajeros.** La ocupacion promedio de los "
        f"{n_caj} cajeros es **{pct_prom:.1f}%**, por debajo del umbral "
        f"configurado ({umbral_ocup}%). Los {n_caj} cajeros actuales alcanzan."
    )

st.markdown(f"**¿Hacen falta mas cajeros?**  \n{veredicto}")
st.markdown(
    f"**¿Cual es la cola maxima alcanzada?**  \n"
    f"La cola maxima registrada fue de **{stats['cola_maxima']} clientes** "
    f"esperando simultaneamente en la cola unica."
)

with st.expander("Ver detalle de ocupacion"):
    for k in range(n_caj):
        st.write(f"- Cajero {k + 1}: {stats['pct_ocup'][k]:.1f}% "
                 f"({stats['acum_ocup'][k]:.2f} min ocupados)")
    st.write(f"- Reloj final: {stats['reloj_final']:.2f} min")
    st.write(f"- Accesos totales a cajero: {stats['cant_accesos']}")
    st.write(f"- Espera promedio en cola: {stats['espera_promedio']:.2f} min")
