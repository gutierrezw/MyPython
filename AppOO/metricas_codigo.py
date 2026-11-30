"""
Métricas de código de AppOO — una fila por commit en la tabla app_metrics.

Mide un commit, no la carpeta: `git archive` extrae sus .py a una carpeta temporal, así que la copia de trabajo
sin comitear, los worktrees de .claude/ y los archivos sin versionar no entran. AppTest/ queda afuera.
radon y vulture corren por subprocess con el Python que ejecuta este script (el .venv).

Lo corre una vez por mes `Agente_MetricasCodigo` vía `registrar_metricas()`, y la serie se ve en la pestaña Código
del System. Bajo AppOO.exe no mide: el release vive en otro directorio, sin fuentes ni repo git.

Uso, desde AppOO/:
    python metricas_codigo.py                    mide HEAD y lo guarda
    python metricas_codigo.py --commit SHA       mide un commit anterior: así se carga la serie
    python metricas_codigo.py --sin-guardar      mide y muestra, sin escribir en la BD

Un commit ya medido se reescribe. Si radon o vulture fallan, no se guarda nada. Si ningún número cambió contra la
medición anterior tampoco: la fila repetiría la previa.
"""

import argparse
import ast
import difflib
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from collections import defaultdict
from itertools import combinations

from Modulos_Mysql import BDsystem


APP_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(APP_DIR)
MIN_LINEAS_DUP = 8
SIMILITUD_CASI = 0.75
_ENV_UTF8 = dict(os.environ, PYTHONIOENCODING="utf-8")
_VULTURE = {
    "unused import": "vulture_imports",
    "unused function": "vulture_funciones",
    "unused method": "vulture_funciones",
    "unused property": "vulture_funciones",
    "unused class": "vulture_clases",
    "unused attribute": "vulture_atributos",
    "unreachable code": "vulture_inalcanzable",
    "unsatisfiable": "vulture_inalcanzable",
    "redundant if": "vulture_inalcanzable",
}
_RESUMEN = (
    ("archivos", "Archivos"),
    ("lineas", "Líneas"),
    ("clases", "Clases"),
    ("funciones", "Funciones"),
    ("func_100", "Funciones > 100 líneas"),
    ("func_200", "Funciones > 200 líneas"),
    ("cc_promedio", "Complejidad promedio"),
    ("cc_d", "radon D"),
    ("cc_e", "radon E"),
    ("cc_f", "radon F"),
    ("dup_lineas", "Duplicación exacta (líneas)"),
    ("rep_copia", "Nombres: copia exacta"),
    ("rep_casi", "Nombres: casi copia"),
    ("vulture_funciones", "vulture: funciones"),
    ("vulture_total", "vulture: total"),
)
_NO_NUMERICAS = ("commit_sha", "fecha_codigo", "detalle")


def medir(commit: str = "HEAD") -> dict:
    """Mide el commit y devuelve la fila de app_metrics. Lanza CalledProcessError si git, radon o vulture fallan."""
    sha = _git("rev-parse", commit)
    fecha = _git("show", "-s", "--format=%cd", "--date=format-local:%Y-%m-%d %H:%M:%S", sha)
    with tempfile.TemporaryDirectory(prefix="app_metrics_") as tmp:
        raiz = _extraer(sha, tmp)
        archivos, funciones, cuerpos, metodos = _scan(raiz)
        bloques, errores_radon = _radon(raiz)
        hallazgos, errores_vulture = _vulture(raiz)
    largas = sorted((f for f in funciones if f[0] > 100), reverse=True)
    duplicados = sorted((v for v in cuerpos.values() if len(v) > 1), key=lambda v: -(len(v) - 1) * v[0][0])
    repetidos = _repetidos(metodos)
    peores = sorted((b for b in bloques if b["rank"] in "DEF"), key=lambda b: -b["complexity"])
    fila = {
        "commit_sha": sha,
        "fecha_codigo": fecha,
        "archivos": len(archivos),
        "lineas": sum(a["lineas"] for a in archivos.values()),
        "clases": sum(a["clases"] for a in archivos.values()),
        "funciones": len(funciones),
        "func_100": len(largas),
        "func_200": sum(1 for f in largas if f[0] > 200),
        "lineas_func_100": sum(f[0] for f in largas),
        "cc_promedio": round(sum(b["complexity"] for b in bloques) / len(bloques), 2) if bloques else None,
        "cc_d": sum(1 for b in peores if b["rank"] == "D"),
        "cc_e": sum(1 for b in peores if b["rank"] == "E"),
        "cc_f": sum(1 for b in peores if b["rank"] == "F"),
        "dup_grupos": len(duplicados),
        "dup_copias": sum(len(v) - 1 for v in duplicados),
        "dup_lineas": sum((len(v) - 1) * v[0][0] for v in duplicados),
        **{f"rep_{k}": len(v) for k, v in repetidos.items()},
        **_contar_vulture(hallazgos),
    }
    fila["detalle"] = json.dumps(
        {
            "versiones": {h: _version(h) for h in ("radon", "vulture")},
            "archivos": archivos,
            "func_100": [{"lineas": n, "funcion": u} for n, u in largas],
            "radon_def": [
                {
                    "rank": b["rank"],
                    "cc": b["complexity"],
                    "bloque": f"{b['archivo']}:{b['lineno']} "
                    + (f"{b['classname']}." if b.get("classname") else "")
                    + b["name"],
                }
                for b in peores
            ],
            "duplicados": [{"lineas": v[0][0], "copias": [u for _, u in v]} for v in duplicados],
            "repetidos": repetidos,
            "vulture": hallazgos,
            "errores": {"radon": errores_radon, "vulture": errores_vulture},
        },
        ensure_ascii=False,
    )
    return fila


def registrar_metricas(commit: str = "HEAD") -> dict:
    """Mide el commit y guarda la fila: lo que llama `Agente_MetricasCodigo`. Bajo AppOO.exe no mide, y sin
    variación contra la medición anterior no guarda."""
    if getattr(sys, "frozen", False):
        return {"resultado": "omitido", "motivo": "AppOO.exe: sin fuentes ni repo git"}
    fila = medir(commit)
    anterior = _medicion_anterior(fila)
    if _sin_variacion(fila, anterior):
        resultado = "sin_variacion"
    else:
        resultado = "guardado" if BDsystem.upsert_app_metrics(fila) else "error_bd"
    return {
        "resultado": resultado,
        "commit": fila["commit_sha"][:7],
        "contra": anterior.get("commit_sha", "")[:7],
        "fecha": fila["fecha_codigo"],
        "lineas": fila["lineas"],
        "cc_promedio": fila["cc_promedio"],
        "cc_f": fila["cc_f"],
        "vulture_funciones": fila["vulture_funciones"],
    }


def formato_numero(v) -> str:
    """Punto de miles y coma decimal; "—" sin dato. Lo usan este script y la pestaña Código del System."""
    if v is None:
        return "—"
    texto = f"{v:,.2f}" if isinstance(v, float) else f"{v:,}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def formato_delta(valor, previo) -> str:
    """Diferencia contra la medición anterior: "=", "+n" o "-n"; "" si falta alguno de los dos."""
    if valor is None or previo is None:
        return ""
    d = round(valor - previo, 2)
    return "=" if d == 0 else f"{'+' if d > 0 else ''}{formato_numero(d)}"


def main():
    parser = argparse.ArgumentParser(description="Mide un commit de AppOO y lo guarda en app_metrics.")
    parser.add_argument("--commit", default="HEAD", help="commit a medir (por defecto HEAD)")
    parser.add_argument("--sin-guardar", action="store_true", help="mide y muestra, sin escribir en la BD")
    args = parser.parse_args()

    with open(os.path.join(APP_DIR, "profiles", "main.json"), encoding="utf-8") as f:
        BDsystem.configure(json.load(f)["db"])
    try:
        fila = medir(args.commit)
    except subprocess.CalledProcessError as e:
        salida = e.stderr.decode("utf-8", "replace") if isinstance(e.stderr, bytes) else e.stderr
        sys.exit(f"No se midió: {' '.join(map(str, e.cmd[:4]))} terminó con {e.returncode}\n{salida}")

    anterior = _medicion_anterior(fila)
    print(f"Commit {fila['commit_sha'][:7]} del {fila['fecha_codigo']}")
    if anterior:
        print(f"Contra {anterior['commit_sha'][:7]} del {anterior['fecha_codigo']}")
    for col, etiqueta in _RESUMEN:
        delta = formato_delta(fila[col], anterior.get(col))
        print(f"  {etiqueta:<28}{formato_numero(fila[col]):>10}{f'  ({delta})' if delta else ''}")

    if args.sin_guardar:
        print("Sin guardar (--sin-guardar).")
    elif _sin_variacion(fila, anterior):
        print(f"Sin guardar: ningún número cambió contra {anterior['commit_sha'][:7]}.")
    elif BDsystem.upsert_app_metrics(fila):
        print("Guardado en app_metrics.")
    else:
        sys.exit("No se guardó: el error de MySQL está arriba.")


def _medicion_anterior(fila: dict) -> dict:
    """La medición guardada justo antes del código de la fila: base del delta y de la variación. {} si no hay."""
    return next(iter(BDsystem.select_app_metrics(antes_de=fila["fecha_codigo"], limite=1)), {})


def _sin_variacion(fila: dict, anterior: dict) -> bool:
    """True si ningún número de la fila cambió contra la medición anterior; sin anterior siempre hay variación.
    Compara a 2 decimales porque `cc_promedio` vuelve de MySQL como float."""
    def igual(a, b) -> bool:
        return a is b if a is None or b is None else round(a - b, 2) == 0

    return bool(anterior) and all(igual(v, anterior.get(c)) for c, v in fila.items() if c not in _NO_NUMERICAS)


def _git(*args, binario: bool = False):
    r = subprocess.run(["git", *args], cwd=REPO_DIR, capture_output=True, check=True)
    return r.stdout if binario else r.stdout.decode("utf-8").strip()


def _extraer(sha: str, destino: str) -> str:
    """Extrae los .py de AppOO del commit, sin AppTest/, y devuelve la carpeta AppOO extraída."""
    tar = _git("archive", "--format=tar", sha, "--", ":(glob)AppOO/**/*.py", binario=True)
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        miembros = [m for m in t.getmembers() if m.isfile() and not m.name.startswith("AppOO/AppTest/")]
        t.extractall(destino, members=miembros, filter="data")
    return os.path.join(destino, "AppOO")


def _scan(raiz: str) -> tuple:
    """Métricas por archivo, funciones con su largo, cuerpos de 8+ líneas por hash y métodos por nombre."""
    archivos, funciones = {}, []
    cuerpos, metodos = defaultdict(list), defaultdict(list)
    for base, _, nombres in os.walk(raiz):
        for nombre in nombres:
            ruta = os.path.join(base, nombre)
            rel = os.path.relpath(ruta, raiz).replace(os.sep, "/")
            with open(ruta, encoding="utf-8-sig", errors="ignore") as f:
                src = f.read()
            try:
                arbol = ast.parse(src)
            except (SyntaxError, ValueError) as e:
                archivos[rel] = {"lineas": src.count("\n"), "clases": 0, "funciones": 0, "error": str(e)}
                continue
            nodos = list(ast.walk(arbol))
            defs = [n for n in nodos if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            clases = [n for n in nodos if isinstance(n, ast.ClassDef)]
            archivos[rel] = {"lineas": src.count("\n"), "clases": len(clases), "funciones": len(defs)}
            for d in defs:
                largo = d.end_lineno - d.lineno + 1
                ubic = f"{rel}:{d.lineno} {d.name}"
                funciones.append((largo, ubic))
                if largo >= MIN_LINEAS_DUP:
                    cuerpo = ast.dump(ast.Module(body=d.body, type_ignores=[]), annotate_fields=False)
                    cuerpos[hashlib.md5(cuerpo.encode()).hexdigest()].append((largo, ubic))
            for c in clases:
                bases = [ast.unparse(b) for b in c.bases]
                for h in c.body:
                    if isinstance(h, (ast.FunctionDef, ast.AsyncFunctionDef)) and not h.name.startswith("__"):
                        metodos[h.name].append({
                            "clase": f"{rel}:{h.lineno} {c.name}",
                            "archivo": rel,
                            "nombre_clase": c.name,
                            "bases": bases,
                            "lineas": h.end_lineno - h.lineno + 1,
                            "cuerpo": ast.unparse(ast.Module(body=h.body, type_ignores=[])),
                        })
    return dict(sorted(archivos.items())), funciones, cuerpos, metodos


def _repetidos(metodos: dict) -> dict:
    """Nombres de método definidos en más de una clase, en cuatro grupos: copia exacta, casi copia (75 % igual o
    más), override (una clase del grupo hereda de otra) y mismo nombre con lógica distinta."""
    grupos = {"copia": [], "casi": [], "override": [], "distinta": []}
    for nombre, lista in sorted(metodos.items()):
        if len({(m["archivo"], m["nombre_clase"]) for m in lista}) < 2:
            continue
        clases = {m["nombre_clase"] for m in lista}
        similitud = max(
            difflib.SequenceMatcher(None, x["cuerpo"], y["cuerpo"]).ratio() for x, y in combinations(lista, 2)
        )
        if any(b in clases for m in lista for b in m["bases"]):
            grupo = "override"
        elif similitud >= 0.999:
            grupo = "copia"
        elif similitud >= SIMILITUD_CASI:
            grupo = "casi"
        else:
            grupo = "distinta"
        grupos[grupo].append({
            "nombre": nombre,
            "lineas": sum(m["lineas"] for m in lista),
            "similitud": round(similitud, 2),
            "clases": [m["clase"] for m in lista],
        })
    return grupos


def _radon(raiz: str) -> tuple:
    """Bloques de `radon cc` (funciones, métodos y clases, sin closures) y los archivos que radon no pudo leer."""
    r = subprocess.run(
        [sys.executable, "-m", "radon", "cc", "-j", "."],
        cwd=raiz, capture_output=True, check=True, env=_ENV_UTF8, timeout=300,
    )
    bloques, errores = [], {}
    for archivo, lista in json.loads(r.stdout.decode("utf-8")).items():
        rel = os.path.normpath(archivo).replace(os.sep, "/")
        if isinstance(lista, list):
            bloques += [dict(b, archivo=rel) for b in lista]
        else:
            errores[rel] = lista.get("error", str(lista))
    return bloques, errores


def _vulture(raiz: str) -> tuple:
    """Hallazgos de vulture con confianza 60 o más. Con 80 no informa funciones, métodos, clases ni variables."""
    def lineas(salida: bytes) -> list:
        # vulture informa la ruta absoluta de la carpeta temporal: se deja relativa a AppOO
        texto = salida.decode("utf-8", "replace").replace("\\", "/")
        return [linea.strip().split(marca, 1)[-1] for linea in texto.splitlines() if linea.strip()]

    marca = os.path.basename(os.path.dirname(raiz)) + "/AppOO/"
    r = subprocess.run(
        [sys.executable, "-m", "vulture", ".", "--min-confidence", "60"],
        cwd=raiz, capture_output=True, env=_ENV_UTF8, timeout=300,
    )
    # 0 sin hallazgos, 3 con hallazgos, 1 algún archivo no se pudo leer (el resto sí se analiza)
    if r.returncode not in (0, 1, 3):
        raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return lineas(r.stdout), lineas(r.stderr)


def _contar_vulture(hallazgos: list) -> dict:
    """Cuenta por tipo. Una variable al 100 % es un argumento sin uso; al 60 %, una variable."""
    cuenta = dict.fromkeys(
        ("vulture_imports", "vulture_funciones", "vulture_clases", "vulture_variables", "vulture_atributos",
         "vulture_argumentos", "vulture_inalcanzable"),
        0,
    )
    for h in hallazgos:
        if "unused variable" in h:
            cuenta["vulture_argumentos" if "(100% confidence" in h else "vulture_variables"] += 1
            continue
        for texto, col in _VULTURE.items():
            if texto in h:
                cuenta[col] += 1
                break
    return {"vulture_total": len(hallazgos), **cuenta}


def _version(herramienta: str) -> str:
    r = subprocess.run([sys.executable, "-m", herramienta, "--version"], capture_output=True, env=_ENV_UTF8)
    return r.stdout.decode("utf-8", "replace").strip()


if __name__ == "__main__":
    main()
