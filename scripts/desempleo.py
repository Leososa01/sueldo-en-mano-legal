# -*- coding: utf-8 -*-
"""
Robot de la prestación por desempleo (23/12/2026).

La app muestra, en «Si te vas o te echan», entre cuánto y cuánto paga por mes
el seguro de desempleo de la ANSES (ley 24.013). Esos montos los fija el
Consejo del Salario junto con el salario mínimo, y desde la Resolución 4/2026
cambian TODOS los meses: el mínimo es la mitad del Salario Mínimo, Vital y
Móvil y el máximo, el salario mínimo entero (la fórmula de la Res. 15/2023,
que la 4/2026 mantiene). La app los traía fijos en el código, con los de
julio de 2026 ($186.200 y $372.400), y el robot de normas solo avisaba cuando
cambiaba el AÑO. Lo encontró ese robot (issue #7 de la app, 23/12/2026).

Fuente: la tabla «Fecha / Salario Mínimo, Vital y Móvil / Prestación por
Desempleo monto mínimo / monto máximo» de
argentina.gob.ar/trabajo/consejodelsalario, que la Secretaría de Trabajo
actualiza cuando sale una resolución (trae los meses que fija la última).

Control cruzado: la serie mensual del salario mínimo de datos.gob.ar
(57.1_SMVMM_0_M_34, de la misma Secretaría) tiene que decir el MISMO salario
mínimo para ese mes, y los montos tienen que cumplir la fórmula (mínimo = la
mitad, máximo = el entero). Por eso publica solo (commit directo, como el
tope del SIPA y los feriados): dos fuentes y la fórmula tienen que coincidir
antes de que un número llegue a la app.
  - Si la página o la API no contestan, el script termina con error y NO toca
    nada (mañana vuelve a probar).
  - Si un mes no cierra (la página dice una cosa y la serie otra, o la fórmula
    no da), ESE mes no se publica y se anota en desacuerdos-desempleo.txt: el
    workflow abre un issue para que lo mire una persona. Los demás meses de la
    tabla siguen.

Lo que escribe en parametros.json:
  prestacionDesempleo  [{desde, minimo, maximo, fuente}], una fila por mes
                       desde que rige ("AAAA-MM-01"), ordenadas. La app toma,
                       para una fecha, la última fila que ya rige. Los meses
                       que la página dejó de mostrar se conservan (el que abre
                       la app cada tanto los necesita).
  fuentes.prestacionDesempleo  cómo se leyó

Guardarraíles (cualquiera que falle = error, sin cambios):
  - cada fila dice «a partir del 1/M/AAAA»: siempre el día 1;
  - los montos son enteros entre PISO y TECHO, y el mínimo es menor que el
    máximo;
  - de un mes al siguiente los montos no bajan (el salario mínimo no baja);
  - la tabla trae entre 1 y 24 filas.
"""
import html
import json
import re
import sys
from datetime import date

import requests

CONSEJO = "https://www.argentina.gob.ar/trabajo/consejodelsalario"
SERIE_SMVM = "57.1_SMVMM_0_M_34"  # salario mínimo, vital y móvil, mensual, pesos corrientes
API = "https://apis.datos.gob.ar/series/api/series/"
DESACUERDOS = "desacuerdos-desempleo.txt"
PISO, TECHO = 50_000, 10_000_000
# Un navegador cualquiera: argentina.gob.ar contesta vacío a algunos clientes sin User-Agent.
CABECERAS = {"User-Agent": "Mozilla/5.0 (robot de la pizarra de Sueldo en Mano)"}


def texto_plano(s):
    """Saca el HTML de una celda y normaliza espacios."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def pesos(texto):
    """'$ 391.200' -> 391200. Entero: los montos del Consejo son redondos."""
    limpio = texto.replace("$", "").replace(".", "").replace(" ", "").replace("\xa0", "")
    if "," in limpio:
        limpio = limpio.split(",")[0]
    if not limpio.isdigit():
        raise RuntimeError(f"No entiendo el monto «{texto}»")
    return int(limpio)


def leer_tabla(pagina):
    """Las filas de la tabla del Consejo: [{desde, smvm, minimo, maximo}]."""
    for tabla in re.findall(r"<table.*?</table>", pagina, re.S | re.I):
        cabecera = texto_plano(re.search(r"<thead.*?</thead>", tabla, re.S | re.I).group(0) if re.search(r"<thead", tabla, re.I) else "")
        if "desempleo" not in cabecera.lower():
            continue
        columnas = [texto_plano(c).lower() for c in re.findall(r"<th[^>]*>(.*?)</th>", tabla, re.S | re.I)]
        try:
            col_fecha = next(i for i, c in enumerate(columnas) if c.startswith("fecha"))
            col_smvm = next(i for i, c in enumerate(columnas) if "salario" in c)
            col_min = next(i for i, c in enumerate(columnas) if "desempleo" in c and "nimo" in c)
            col_max = next(i for i, c in enumerate(columnas) if "desempleo" in c and "ximo" in c)
        except StopIteration:
            raise RuntimeError(f"La tabla cambió de columnas: {columnas}")
        filas = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tabla, re.S | re.I):
            celdas = [texto_plano(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
            if len(celdas) < len(columnas):
                continue  # la fila de la cabecera
            m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", celdas[col_fecha])
            if not m:
                raise RuntimeError(f"No entiendo la fecha «{celdas[col_fecha]}»")
            dia, mes, anio = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if dia != 1:
                raise RuntimeError(f"Una fila no arranca el día 1: «{celdas[col_fecha]}»")
            filas.append({
                "desde": f"{anio}-{mes:02d}-01",
                "smvm": pesos(celdas[col_smvm]),
                "minimo": pesos(celdas[col_min]),
                "maximo": pesos(celdas[col_max]),
            })
        if not 1 <= len(filas) <= 24:
            raise RuntimeError(f"La tabla trae {len(filas)} filas, fuera de lo razonable")
        return filas
    raise RuntimeError("La página ya no tiene la tabla de la prestación por desempleo")


def bajar_pagina():
    r = requests.get(CONSEJO, headers=CABECERAS, timeout=60)
    r.raise_for_status()
    return r.content.decode("utf-8", "replace")


def bajar_smvm(limite=60):
    """{'AAAA-MM': salario mínimo} de los últimos `limite` meses que tiene la serie (trae también los ya fijados por venir)."""
    r = requests.get(
        API,
        params={"ids": SERIE_SMVM, "limit": limite, "sort": "desc", "format": "json"},
        headers=CABECERAS,
        timeout=60,
    )
    r.raise_for_status()
    datos = r.json().get("data") or []
    serie = {fecha[:7]: int(round(valor)) for fecha, valor in datos if valor is not None}
    if len(serie) < 3:
        raise RuntimeError(f"La serie del salario mínimo devolvió muy poco: {datos!r}")
    return serie


def controlar(fila, serie):
    """None si la fila cierra; si no, qué no cierra (y ese mes no se publica)."""
    mes = fila["desde"][:7]
    problemas = []
    for clave in ("smvm", "minimo", "maximo"):
        if not PISO <= fila[clave] <= TECHO:
            problemas.append(f"{clave} {fila[clave]} fuera de rango")
    if fila["minimo"] * 2 != fila["maximo"]:
        problemas.append(f"el mínimo {fila['minimo']} no es la mitad del máximo {fila['maximo']}")
    if fila["maximo"] != fila["smvm"]:
        problemas.append(f"el máximo {fila['maximo']} no es el salario mínimo {fila['smvm']} de la misma fila")
    if mes not in serie:
        problemas.append(f"la serie de datos.gob.ar todavía no tiene {mes}")
    elif serie[mes] != fila["smvm"]:
        problemas.append(f"la página dice salario mínimo {fila['smvm']} y la serie de datos.gob.ar {serie[mes]}")
    return f"{mes}: " + "; ".join(problemas) if problemas else None


def main():
    hoy = date.today()
    with open("parametros.json", encoding="utf-8") as f:
        actual = json.load(f)

    serie = bajar_smvm()
    filas = leer_tabla(bajar_pagina())

    por_mes = {f["desde"]: {k: f[k] for k in ("desde", "minimo", "maximo", "fuente")} for f in actual.get("prestacionDesempleo") or []}
    desacuerdos, publicadas = [], []
    for fila in filas:
        problema = controlar(fila, serie)
        if problema:
            print(f"No cierra, {fila['desde'][:7]} queda como estaba: {problema}")
            desacuerdos.append(problema)
            continue
        por_mes[fila["desde"]] = {"desde": fila["desde"], "minimo": fila["minimo"], "maximo": fila["maximo"], "fuente": CONSEJO}
        publicadas.append(fila["desde"][:7])

    lista = [por_mes[d] for d in sorted(por_mes)]
    for antes, despues in zip(lista, lista[1:]):
        if despues["minimo"] < antes["minimo"] or despues["maximo"] < antes["maximo"]:
            raise RuntimeError(f"Los montos bajan de {antes['desde'][:7]} a {despues['desde'][:7]}: {antes} → {despues}")

    if desacuerdos:
        with open(DESACUERDOS, "w", encoding="utf-8") as f:
            f.write("\n".join(desacuerdos) + "\n")

    nuevo = json.loads(json.dumps(actual))
    nuevo["prestacionDesempleo"] = lista
    nuevo.setdefault("fuentes", {})["prestacionDesempleo"] = (
        "Ley 24.013, arts. 118 y 135; fórmula de la Res. 15/2023 del Consejo del Salario (mínimo = la mitad del "
        "SMVM, máximo = el SMVM entero), mantenida por la Res. 4/2026. Tabla de argentina.gob.ar/trabajo/consejodelsalario, "
        f"controlada contra la serie {SERIE_SMVM} de datos.gob.ar. Robot diario (scripts/desempleo.py). "
        f"Una fila por mes desde que rige; la app toma la última que ya rige. Último mes leído al {hoy.isoformat()}: "
        f"{lista[-1]['desde'][:7] if lista else 'ninguno'}."
    )

    sin_meta = lambda d: {k: v for k, v in d.items() if k not in ("version", "actualizado", "fuentes")}  # noqa: E731
    if sin_meta(nuevo) == sin_meta(actual):
        print(f"Sin cambios: los montos ya están publicados hasta {lista[-1]['desde'][:7] if lista else 'ninguno'}.")
        return

    nuevo["version"] = actual["version"] + 1
    nuevo["actualizado"] = hoy.isoformat()
    with open("parametros.json", "w", encoding="utf-8") as f:
        json.dump(nuevo, f, ensure_ascii=False, indent=2)
        f.write("\n")
    for fila in lista:
        if fila["desde"][:7] in publicadas:
            print(f"{fila['desde'][:7]}: mínimo {fila['minimo']:,} · máximo {fila['maximo']:,}")
    print(f"parametros.json -> version {nuevo['version']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"ERROR, no se tocó nada: {e}", file=sys.stderr)
        sys.exit(1)
