"""Regenera el grafo de graphify de AppOO si el código cambió desde la última corrida.

Uso: python AppTest/graphify_refresh.py [--forzar]

- La entrada es una copia de los .py de AppOO (sin AppTest/) armada con git archive en la carpeta temporal de
  Windows, que vive solo mientras corre graphify y se borra al terminar: no quedan copias del programa.
- El grafo queda en Documents\\graphify-appoo\\graphify-out, fuera de MyPython y del vault: son públicos.
- El grafo queda sellado con el último commit que tocó esos .py. Si no cambió, no corre nada.
- Solo AST local: --code-only, --no-label y sin claves de API en el entorno de graphify.
- Cada comunidad se nombra por el .py que más nodos le aporta, sin LLM: lo arma el script en .graphify_labels.json.
Condiciones y resultado: 20-Proyecto/plan-refactor.md, Fase 2.
"""
import argparse
import collections
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path


COPIA = Path(tempfile.gettempdir()) / "graphify-appoo" / "AppOO"
SALIDA = Path(os.environ["USERPROFILE"]) / "Documents" / "graphify-appoo" / "graphify-out"
SELLO = SALIDA / ".appoo_commit"
ETIQUETAS = SALIDA / ".graphify_labels.json"
PATHSPEC = [":(glob)AppOO/**/*.py", ":(exclude)AppOO/AppTest/**"]
# las claves con las que graphify elige un backend de LLM: sin ellas no puede mandar código afuera
CLAVES_API = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "MOONSHOT_API_KEY",
    "DEEPSEEK_API_KEY",
)


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True).stdout


def nombrar_comunidades():
    """Nombra cada comunidad por su .py dominante; si el nombre se repite, le suma su nodo de más grado."""
    grafo = json.loads((SALIDA / "graph.json").read_text(encoding="utf-8"))
    grado = collections.Counter()
    for arista in grafo["links"]:
        grado[arista["source"]] += 1
        grado[arista["target"]] += 1
    # un nombre que está en dos carpetas (__init__.py) va con su ruta
    rutas = {n["source_file"] for n in grafo["nodes"] if n.get("source_file")}
    repetido = collections.Counter(Path(r).name for r in rutas)
    archivo = {r: r if repetido[Path(r).name] > 1 else Path(r).name for r in rutas}
    miembros = collections.defaultdict(list)
    for nodo in grafo["nodes"]:
        miembros[nodo["community"]].append(nodo)

    base = {}
    for cid, nodos in miembros.items():
        # los nodos sin archivo son librerías externas (file_type concept)
        con_archivo = [n for n in nodos if n.get("source_file")]
        peso = collections.defaultdict(lambda: [0, 0])
        for n in con_archivo:
            peso[archivo[n["source_file"]]][0] += 1
            peso[archivo[n["source_file"]]][1] += grado[n["id"]]
        orden = sorted(peso, key=lambda a: (-peso[a][0], -peso[a][1], a))
        if not orden:
            nombre = "librerías externas"
        else:
            nombre = orden[0]
            if len(orden) > 1 and peso[orden[1]][0] >= 0.2 * len(con_archivo):
                nombre += " + " + orden[1]
            if len(con_archivo) < len(nodos) / 2:
                nombre += " + librerías"
        # el hub es el nodo de código de más grado, sin contar el nodo del archivo
        codigo = [n for n in nodos if n.get("file_type") == "code" and not n["label"].endswith(".py")]
        hub = min(codigo or nodos, key=lambda n: (-grado[n["id"]], str(n["id"])))
        base[cid] = (nombre, str(hub["label"]).strip().removesuffix("()").lstrip("."))

    usos = collections.Counter(nombre for nombre, _ in base.values())
    nombres = {cid: nombre if usos[nombre] == 1 else f"{nombre} · {hub}" for cid, (nombre, hub) in base.items()}
    usos = collections.Counter(nombres.values())
    nombres = {cid: nombre if usos[nombre] == 1 else f"{nombre} #{cid}" for cid, nombre in nombres.items()}
    ETIQUETAS.write_text(json.dumps({str(cid): nombre for cid, nombre in sorted(nombres.items())},
                                    ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Regenera el grafo de graphify de AppOO")
    parser.add_argument("--forzar", action="store_true", help="regenera aunque el sello coincida")
    args = parser.parse_args()

    if shutil.which("graphify") is None:
        raise SystemExit("graphify no está en el PATH (se instala con uv tool install graphifyy)")

    # los pathspec y git archive son relativos a la carpeta actual: se corre desde la raíz de MyPython
    os.chdir(git("rev-parse", "--show-toplevel", cwd=Path(__file__).resolve().parent).decode().strip())
    commit = git("log", "-1", "--format=%H", "HEAD", "--", *PATHSPEC).decode().strip()
    sin_comitear = [linea for linea in git("status", "--porcelain", "--", *PATHSPEC).decode().splitlines() if linea]

    sello = SELLO.read_text(encoding="utf-8").strip() if SELLO.exists() else ""
    if sello == commit and not args.forzar:
        print(f"grafo al día: {commit[:7]}")
    else:
        # una copia que quedó de una corrida cortada se borra: un .py borrado o movido no puede entrar al grafo
        shutil.rmtree(COPIA.parent, ignore_errors=True)
        SALIDA.mkdir(parents=True, exist_ok=True)
        # los nombres de la corrida anterior se borran: son de otras comunidades
        for viejo in (ETIQUETAS, ETIQUETAS.with_name(ETIQUETAS.name + ".sig")):
            viejo.unlink(missing_ok=True)
        # GRAPHIFY_OUT saca la salida de la copia. Sin respaldo por fecha: con nombres propios graphify copia el
        # grafo a graphify-out/<fecha>/ en cada corrida, y lo que copiaría se regenera con este script
        entorno = {k: v for k, v in os.environ.items() if k not in CLAVES_API} | {
            "GRAPHIFY_OUT": str(SALIDA), "GRAPHIFY_NO_BACKUP": "1"}
        cluster = ["graphify", "cluster-only", str(COPIA), "--no-label"]
        try:
            # el tar trae el prefijo AppOO/, así que se extrae en la carpeta de arriba
            tar = git("archive", "--format=tar", commit, "--", *PATHSPEC)
            with tarfile.open(fileobj=io.BytesIO(tar)) as archivo:
                archivo.extractall(COPIA.parent, filter="data")
            subprocess.run(["graphify", "extract", str(COPIA), "--code-only", "--force"], check=True, env=entorno)
            subprocess.run(cluster, check=True, env=entorno)
            nombrar_comunidades()
            # la segunda pasada reusa .graphify_labels.json, sin LLM: el reporte y el html salen con esos nombres
            subprocess.run(cluster, check=True, env=entorno)
        finally:
            shutil.rmtree(COPIA.parent, ignore_errors=True)

        SELLO.write_text(commit + "\n", encoding="utf-8")
        print(f"grafo regenerado: {sello[:7] or 'sin sello'} -> {commit[:7]}")

    if sin_comitear:
        print(f"el grafo no incluye {len(sin_comitear)} .py sin comitear")


if __name__ == "__main__":
    main()
