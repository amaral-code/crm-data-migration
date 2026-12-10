"""python -m migracao preparar            limpa, deduplica, gera saida/*.csv e docs/qualidade.md
python -m migracao carregar --org ALIAS  prepara e carrega na org, e grava docs/carga.md
python -m migracao conferir --org ALIAS  só lê: a org ainda bate com a origem? (resultados/reconciliacao.json)"""
import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from . import carga, relatorio
from .fontes import carregar as origem
from .transformar import ORDEM, preparar

RAIZ = Path(__file__).resolve().parents[1]


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m migracao", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("comando", choices=["preparar", "carregar", "conferir"])
    p.add_argument("--org", help="alias da org na Salesforce CLI (só para carregar)")
    a = p.parse_args(argv)

    if a.comando != "preparar" and not a.org:
        p.error(f"{a.comando} precisa de --org")
    o = origem()
    lotes, numeros = preparar(o)
    if a.comando == "conferir":
        sys.exit(conferir(a.org, o, lotes))
    (RAIZ / "docs").mkdir(exist_ok=True)
    (RAIZ / "docs/qualidade.md").write_text(relatorio.qualidade_md(o, lotes, numeros), encoding="utf-8", newline="\n")
    saida = RAIZ / "saida"
    for i, objeto in enumerate(ORDEM, 1):
        carga.gravar_csv(lotes[objeto].dados, saida / f"{i:02d}_{objeto}.csv")
    print(f"{sum(len(lotes[x].dados) for x in ORDEM)} registros preparados em {saida}; relatório em docs/qualidade.md")

    if a.comando == "carregar":
        resultado = carga.carregar(a.org, lotes, saida / "carga")
        conferencia = carga.conferir(a.org, lotes, saida / "carga")
        negocio = carga.conferir_negocio(a.org, o, saida / "carga")
        (RAIZ / "docs/carga.md").write_text(relatorio.carga_md(a.org, resultado, conferencia, negocio),
                                            encoding="utf-8", newline="\n")
        for objeto in ORDEM:
            r = resultado[objeto]
            print(f"{objeto}: {r['processados']} enviados, {r['falhas']} falhas", r.get("motivos") or "")
        print("na org (esperado, encontrado):", conferencia)
        for medida, origem_v, org_v in negocio:
            print(f"{medida}: origem {origem_v:,.2f} | org {org_v:,.2f}")


def conferir(org: str, o, lotes) -> int:
    """Reconciliação sem gravar nada na org: contagem por objeto e números de negócio."""
    pasta = RAIZ / "saida" / "conferencia"
    pasta.mkdir(parents=True, exist_ok=True)
    contagem = carga.conferir(org, lotes, pasta)
    negocio = carga.conferir_negocio(org, o, pasta)
    diferencas = [f"{obj}: esperado {e}, na org {n}" for obj, (e, n) in contagem.items() if e != n]
    diferencas += [f"{m}: origem {a:,.2f}, org {b:,.2f}" for m, a, b in negocio if round(a, 2) != round(b, 2)]
    r = {"conferido_em": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
         "contagem": {k: {"esperado": e, "na_org": n} for k, (e, n) in contagem.items()},
         "negocio": [{"medida": m, "origem": a, "org": b} for m, a, b in negocio],
         "diferencas": diferencas}
    (RAIZ / "resultados").mkdir(exist_ok=True)
    (RAIZ / "resultados" / "reconciliacao.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n",
                                                         encoding="utf-8", newline="\n")
    print("\n".join(diferencas) or "a org bate com a origem")
    return 1 if diferencas else 0


if __name__ == "__main__":
    main()
