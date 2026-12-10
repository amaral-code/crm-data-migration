"""O 100% de precisão e recall da deduplicação é do método ou da sujeira fácil?

1. Outras seeds: a mesma regra em 10 bases geradas com seeds diferentes.
2. Sujeira que a regra não espera, aplicada só nas duplicatas (a cópia
   refeita), numa fração crescente delas:
   - contas: um erro de digitação no nome ("Silva Ltda." vira "Silav Ltda.");
   - contas: número de funcionários atualizado no cadastro refeito;
   - contatos e leads: e-mail com erro de digitação no domínio.
   Mede precisão e recall de novo, contra o mesmo gabarito.

3. A alternativa "aproximada" para contas: os mesmos 4 campos iguais e o
   nome a no máximo 1 erro de digitação (distância de Damerau-Levenshtein).
   Só aqui, no experimento: entra na migração se ganhar recall sem perder
   precisão.

    python experimentos/robustez_dedup.py     # grava resultados/robustez_dedup.csv
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from migracao import qualidade  # noqa: E402
from migracao.deduplicacao import agrupar  # noqa: E402
from migracao.fontes import carregar  # noqa: E402
from migracao.limpeza import chave_texto, padronizar  # noqa: E402

TABELAS = ["accounts", "contacts", "leads"]
ID = {"accounts": "account_id", "contacts": "contact_id", "leads": "lead_id"}
FRACOES = [0.0, 0.1, 0.25, 0.5]


def distancia_1(a: str, b: str) -> bool:
    """Verdadeiro se a e b diferem por no máximo 1 troca, inserção, remoção ou inversão de vizinhas."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        dif = [i for i in range(len(a)) if a[i] != b[i]]
        return len(dif) == 1 or (len(dif) == 2 and dif[1] == dif[0] + 1
                                 and a[dif[0]] == b[dif[1]] and a[dif[1]] == b[dif[0]])
    curto, longo = sorted((a, b), key=len)
    return any(longo[:i] + longo[i + 1:] == curto for i in range(len(longo)))


def agrupar_aproximado(df: pd.DataFrame) -> pd.Series:
    """Regra exata, mais: mesmos 4 campos e nome a 1 erro de distância."""
    mapa = agrupar("accounts", df).to_dict()

    def raiz(i):
        while mapa[i] != i:
            i = mapa[i]
        return i
    bloco = df.assign(_n=df["name"].map(chave_texto)).dropna(subset=["_n"])
    for _, g in bloco.groupby(["state", "industry", "company_size", "employees"]):
        linhas = list(zip(g["account_id"], g["_n"]))
        for x in range(len(linhas)):
            for y in range(x + 1, len(linhas)):
                (i, a), (j, b) = linhas[x], linhas[y]
                if a != b and distancia_1(a, b):
                    ri, rj = raiz(i), raiz(j)
                    if ri != rj:
                        menor, maior = sorted((ri, rj))
                        mapa[maior] = menor
    return pd.Series({i: raiz(i) for i in mapa})


def medir(bruto: dict, gabarito: pd.DataFrame, nome: str, aproximado: bool = False) -> dict:
    p = padronizar(nome, bruto[nome])
    if not aproximado:
        return qualidade.deduplicacao(nome, p, gabarito)
    dup = gabarito[(gabarito.table == nome) & (gabarito.issue == "duplicate")]
    reais = set(zip(dup.record_id, dup.original_value))
    achados = {(i, s) for i, s in agrupar_aproximado(p).items() if i != s}
    certos = len(reais & achados)
    return {"reais": len(reais), "achadas": len(achados), "certas": certos,
            "precisao": certos / len(achados) if achados else 1.0, "recall": certos / len(reais)}


def troca_letras(texto: str, rng) -> str:
    """Troca duas letras vizinhas do meio da primeira palavra longa: o erro de digitação mais comum."""
    palavras = texto.split(" ")
    for k, p in enumerate(palavras):
        if len(p) >= 5:
            i = int(rng.integers(1, len(p) - 2))
            palavras[k] = p[:i] + p[i + 1] + p[i] + p[i + 2:]
            return " ".join(palavras)
    return texto


def sujar_duplicatas(bruto: dict, gabarito: pd.DataFrame, nome: str, tipo: str, fracao: float, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    dup_ids = gabarito[(gabarito.table == nome) & (gabarito.issue == "duplicate")].record_id.tolist()
    alvo = set(rng.choice(dup_ids, int(round(len(dup_ids) * fracao)), replace=False)) if fracao else set()
    df = bruto[nome].copy()
    linhas = df[ID[nome]].isin(alvo)
    if tipo == "nome com erro de digitação":
        df.loc[linhas, "name"] = df.loc[linhas, "name"].map(lambda v: troca_letras(v, rng) if isinstance(v, str) else v)
    elif tipo == "funcionários atualizados":
        df.loc[linhas, "employees"] = (df.loc[linhas, "employees"] * 1.1).round().astype(df["employees"].dtype)
    elif tipo == "e-mail com erro no domínio":
        df.loc[linhas, "email"] = df.loc[linhas, "email"].map(
            lambda v: v.replace("@", "@x") if isinstance(v, str) and "@" in v else v)
    return {**bruto, nome: df}


def main() -> None:
    linhas = []
    for seed in range(1, 11):
        o = carregar(seed)
        for nome in TABELAS:
            m = medir(o.bruto, o.gabarito, nome)
            linhas.append({"teste": "outra seed", "seed": seed, "tabela": nome, "fracao_afetada": 0.0, **m})
        print(f"seed {seed} ok", file=sys.stderr)

    o = carregar(42)
    cenarios = [("accounts", "nome com erro de digitação"), ("accounts", "funcionários atualizados"),
                ("contacts", "e-mail com erro no domínio"), ("leads", "e-mail com erro no domínio")]
    for nome, tipo in cenarios:
        for f in FRACOES:
            bruto = sujar_duplicatas(o.bruto, o.gabarito, nome, tipo, f, seed=7)
            m = medir(bruto, o.gabarito, nome)
            linhas.append({"teste": tipo, "seed": 42, "tabela": nome, "fracao_afetada": f, **m})

    for seed in [42, *range(1, 11)]:
        o2 = carregar(seed)
        m = medir(o2.bruto, o2.gabarito, "accounts", aproximado=True)
        linhas.append({"teste": "regra aproximada, outra seed", "seed": seed, "tabela": "accounts", "fracao_afetada": 0.0, **m})
    for f in FRACOES:
        bruto = sujar_duplicatas(o.bruto, o.gabarito, "accounts", "nome com erro de digitação", f, seed=7)
        m = medir(bruto, o.gabarito, "accounts", aproximado=True)
        linhas.append({"teste": "regra aproximada, nome com erro de digitação", "seed": 42, "tabela": "accounts",
                       "fracao_afetada": f, **m})

    df = pd.DataFrame(linhas)
    (RAIZ / "resultados").mkdir(exist_ok=True)
    df.to_csv(RAIZ / "resultados" / "robustez_dedup.csv", index=False, float_format="%.4f", lineterminator="\n")
    seeds = df[df.teste == "outra seed"]
    print("outras seeds: precisão mín", seeds.precisao.min().round(4), "recall mín", seeds.recall.min().round(4))
    ap = df[df.teste == "regra aproximada, outra seed"]
    print("regra aproximada em 11 seeds: precisão mín", ap.precisao.min().round(4), "recall mín", ap.recall.min().round(4),
          "pares errados no total", int((ap.achadas - ap.certas).sum()))
    print(df[~df.teste.str.contains("seed")][["teste", "tabela", "fracao_afetada", "achadas", "precisao", "recall"]].to_string(index=False))


if __name__ == "__main__":
    main()
