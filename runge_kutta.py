# -*- coding: utf-8 -*-
"""
runge_kutta.py
==============

Modulo GENERICO y REUTILIZABLE de Runge-Kutta de 4to orden (RK4) para resolver
ecuaciones diferenciales ordinarias de la forma:

        dY/dt = f(t, Y)

Este ejercicio puntual de la disqueria EDEN NO usa ecuaciones diferenciales
(no hay ninguna variable continua que evolucione con una ODE), asi que este
modulo queda armado aparte, listo para reutilizar en otros TPs de la misma
catedra que si tengan una ODE (por ejemplo una variable de "paciencia" o
"dolor" que decae con el tiempo hasta un umbral de abandono).

RK4 clasico para un paso h:
        k1 = f(t,        Y)
        k2 = f(t + h/2,  Y + h/2 * k1)
        k3 = f(t + h/2,  Y + h/2 * k2)
        k4 = f(t + h,    Y + h   * k3)
        Y(t+h) = Y + (h/6) * (k1 + 2*k2 + 2*k3 + k4)

Soporta Y escalar o Y vectorial (usando numpy).
"""

import numpy as np


def paso_rk4(f, t, y, h):
    """
    Avanza UN paso de tamano h con RK4.

    Parametros:
        f -> funcion f(t, y) que devuelve dY/dt.
        t -> tiempo actual.
        y -> valor actual de Y (escalar o np.ndarray).
        h -> tamano del paso.

    Devuelve el valor de Y en t + h.
    """
    k1 = f(t, y)
    k2 = f(t + h / 2.0, y + (h / 2.0) * k1)
    k3 = f(t + h / 2.0, y + (h / 2.0) * k2)
    k4 = f(t + h, y + h * k3)
    return y + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)


def resolver_rk4(f, y0, t0, t_final, h):
    """
    Resuelve la ODE dY/dt = f(t, Y) desde t0 hasta t_final con paso h.

    Parametros:
        f       -> funcion f(t, y).
        y0      -> condicion inicial (escalar o np.ndarray).
        t0      -> tiempo inicial.
        t_final -> tiempo final.
        h       -> paso de integracion.

    Devuelve (ts, ys):
        ts -> np.ndarray con los tiempos.
        ys -> np.ndarray con los valores de Y en cada tiempo.
    """
    if h <= 0:
        raise ValueError("El paso h debe ser positivo.")

    ts = [t0]
    ys = [np.array(y0, dtype=float)]

    t = t0
    y = np.array(y0, dtype=float)

    # Se integra paso a paso hasta alcanzar (o pasar) t_final.
    while t < t_final - 1e-12:
        # Ajustar el ultimo paso para no pasarse de t_final.
        paso = min(h, t_final - t)
        y = paso_rk4(f, t, y, paso)
        t = t + paso
        ts.append(t)
        ys.append(y.copy())

    return np.array(ts), np.array(ys)


# ---------------------------------------------------------------------------
#  Caso de ejemplo simple para probar el modulo de forma independiente.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Ejemplo clasico: decaimiento exponencial  dY/dt = -k * Y
    # Solucion analitica: Y(t) = Y0 * e^(-k t).
    # Sirve como modelo de una variable que "decae" (paciencia, dolor, etc.).
    k = 0.5
    y0 = 100.0

    def f(t, y):
        return -k * y

    ts, ys = resolver_rk4(f, y0=y0, t0=0.0, t_final=10.0, h=0.5)

    print("  t      Y_RK4      Y_analitica     error")
    for t, y in zip(ts, ys):
        analitica = y0 * np.exp(-k * t)
        y_val = float(np.ravel(y)[0])
        print(f"{t:5.2f}  {y_val:10.5f}  {analitica:12.5f}  {abs(y_val - analitica):.2e}")
