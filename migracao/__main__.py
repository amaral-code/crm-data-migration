"""python -m migracao preparar            limpa, deduplica, gera saida/*.csv e docs/qualidade.md
python -m migracao carregar --org ALIAS  prepara e carrega na org, e grava docs/carga.md"""
import argparse
from pathlib import Path

from . import carga, relatorio
from .fontes import carregar as origem
from .transformar import ORDEM, preparar

RAIZ = Path(__file__).resolve().parents[1]


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m migracao", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("comando", choices=["preparar", "carregar"])
    p.add_argument("--org", help="alias da org na Salesforce CLI (só para carregar)")
    a = p.parse_args(argv)

    o = origem()
    lotes, numeros = preparar(o)
    (RAIZ / "docs").mkdir(exist_ok=True)
    (RAIZ / "docs/qualidade.md").write_text(relatorio.qualidade_md(o, lotes, numeros), encoding="utf-8", newline="\n")
    saida = RAIZ / "saida"
    for i, objeto in enumerate(ORDEM, 1):
        carga.gravar_csv(lotes[objeto].dados, saida / f"{i:02d}_{objeto}.csv")
    print(f"{sum(len(lotes[x].dados) for x in ORDEM)} registros preparados em {saida}; relatório em docs/qualidade.md")

    if a.comando == "carregar":
        if not a.org:
            p.error("carregar precisa de --org")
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


if __name__ == "__main__":
    main()
