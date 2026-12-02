"""Mede a qualidade dos cadastros antes e depois, e a limpeza contra o gabarito do gerador.

Duas medidas diferentes, de propósito:
- `problemas`: o que dá para contar só olhando os dados (o que um analista teria num projeto
  real, sem gabarito). Serve para o "antes e depois".
- `contra_gabarito`: quanto da sujeira injetada a limpeza achou e corrigiu. Só existe porque
  a origem é sintética, e é o que prova que as regras funcionam.
"""
import re

import pandas as pd

from .deduplicacao import ID, agrupar
from .limpeza import EMAIL, TEXTO, chave_texto, vazio

E164 = re.compile(r"^\+55\d{10,11}$")
VAZIOS = {"accounts": ["city"], "contacts": ["seniority"], "leads": ["industry"]}
NOMES = {"accounts": "Contas", "contacts": "Contatos", "leads": "Leads"}


def _caixa_errada(v) -> bool:
    if not isinstance(v, str):
        return False
    letras = [c for c in v if c.isalpha()]
    return len(letras) > 1 and (all(c.isupper() for c in letras) or all(c.islower() for c in letras))


def _espaco_errado(v) -> bool:
    return isinstance(v, str) and (v != v.strip() or "  " in v)


def problemas(nome: str, df: pd.DataFrame) -> dict[str, int]:
    """Linhas com cada tipo de problema, contadas só pelos dados."""
    texto = TEXTO[nome][:1] if nome != "leads" else ["company"]  # a coluna de nome do cadastro
    grupos = agrupar(nome, df)
    r = {
        "duplicadas": int((grupos != grupos.index).sum()),
        "caixa errada": int(df[texto[0]].map(_caixa_errada).sum()),
        "espaço sobrando": int(df[texto[0]].map(_espaco_errado).sum()),
        "campo vazio": int(df[VAZIOS[nome]].map(vazio).any(axis=1).sum()),
    }
    if "email" in df:
        r["e-mail inválido"] = int(df["email"].map(lambda v: not vazio(v) and not EMAIL.match(str(v))).sum())
        r["e-mail vazio"] = int(df["email"].map(vazio).sum())
    if "phone" in df:
        r["telefone fora do padrão"] = int(df["phone"].map(lambda v: not vazio(v) and not E164.match(str(v))).sum())
    return r


def deduplicacao(nome: str, padronizado: pd.DataFrame, gabarito: pd.DataFrame) -> dict[str, float]:
    """Precisão e recall dos pares (duplicata, sobrevivente) contra o gabarito."""
    dup = gabarito[(gabarito.table == nome) & (gabarito.issue == "duplicate")]
    reais = set(zip(dup.record_id, dup.original_value))
    mapa = agrupar(nome, padronizado)
    achados = {(i, s) for i, s in mapa.items() if i != s}
    certos = len(reais & achados)
    return {"reais": len(reais), "achadas": len(achados), "certas": certos,
            "precisao": certos / len(achados) if achados else 1.0,
            "recall": certos / len(reais) if reais else 1.0}


def so_pelo_nome(padronizado: pd.DataFrame) -> int:
    """Quantas contas a regra ingênua (só o nome) juntaria a uma empresa que NÃO é a mesma."""
    chave = padronizado["name"].map(chave_texto)
    empresa = padronizado["account_id"].map(agrupar("accounts", padronizado))
    # num grupo de mesmo nome com k empresas de verdade, k - 1 seriam engolidas pela primeira
    return int((empresa.groupby(chave).nunique() - 1).sum())


def campos_iguais(nome: str, final: pd.DataFrame, referencia: pd.DataFrame) -> dict[str, float]:
    """Fração de cada coluna igual à referência limpa, nos registros que sobreviveram."""
    chave = ID[nome]
    ref, fim = referencia.set_index(chave), final.set_index(chave)
    comuns = ref.index.intersection(fim.index)
    colunas = TEXTO[nome] + [c for c in ("email", "phone") if c in ref] + VAZIOS[nome]
    out = {}
    for c in colunas:
        a, b = ref.loc[comuns, c].astype("string"), fim.loc[comuns, c].astype("string")
        out[c] = float(((a == b) | (a.isna() & b.isna())).sum() / len(comuns))
    return out
