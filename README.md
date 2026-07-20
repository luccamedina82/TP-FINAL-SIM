# TP Final — Simulación · Disquería EDEN

Simulador de **eventos discretos** (next-event) para el ejercicio de la disquería
EDEN — Cátedra de Simulación, UTN FRC.

## Enunciado (resumen)

Al subsuelo de la disquería llegan clientes (exponencial, media 2 min). Un 20% solo
mira discos (3 min fijos) y se va; el 80% consulta a los cajeros (2 cajeros, **una
sola cola**). De los que consultan, un 40% ya sabe qué comprar (paga y se va) y el
60% quiere escuchar el disco en cabina (U(3,5) min) antes de decidir: al terminar,
un 30% vuelve a la **misma cola única** a pagar y el 70% se retira. Los cajeros
tardan siempre 2 min fijos.

**Preguntas:** ¿hacen falta más cajeros? ¿cuál es la cola máxima?

## Archivos

- `motor_simulacion.py` — motor de simulación por próximo evento. 100% genérico:
  todos los parámetros del enunciado se pasan como argumentos (medias, %, tiempos,
  **N cajeros**). Genera el vector de estado evento por evento, con un bloque de
  columnas por cada cliente activo (slots reutilizables, igual que el Excel manual).
- `dashboard.py` — app de Streamlit: sidebar con todos los parámetros editables,
  vector de estado completo, KPIs, gráfico de evolución de la cola, Gantt de
  ocupación de cajeros y conclusión automática.
- `runge_kutta.py` — módulo genérico de RK4 (no lo usa este TP; queda listo para
  otros ejercicios de la cátedra que sí tengan una ODE).

## Cómo correrlo

1. Instalar las dependencias necesarias:

```bash
pip install streamlit plotly pandas numpy
```

2. Inicializar la aplicación:

```bash
python -m streamlit run dashboard.py
```
