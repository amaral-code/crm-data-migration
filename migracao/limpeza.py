"""Padronização campo a campo. Cada função recebe um valor e devolve o valor limpo (ou None).

Regra geral: só corrige o que dá para corrigir com certeza. O que não dá (e-mail sem @,
campo vazio) fica vazio e é contado no relatório, em vez de virar um valor inventado.
"""
import re

import pandas as pd

PARTICULAS = {"da", "de", "do", "das", "dos", "e"}
# sufixos de razão social que têm grafia própria
SUFIXOS = {"me": "ME", "epp": "EPP", "ltda": "Ltda", "ltda.": "Ltda.", "s/a": "S/A", "s.a.": "S.A.", "s.a": "S.A",
           "eireli": "EIRELI", "ei": "EI"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def vazio(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and not v.strip())


def espacos(v):
    """Tira espaço das pontas e junta espaços repetidos no meio."""
    if vazio(v):
        return None
    return re.sub(r"\s+", " ", str(v)).strip()


def _palavra(p: str, primeira: bool) -> str:
    baixa = p.lower()
    if baixa in SUFIXOS:
        return SUFIXOS[baixa]
    if baixa in PARTICULAS:
        return baixa
    # "silva-santos" e "d'avila": cada parte com a primeira maiúscula
    return re.sub(r"[A-Za-zÀ-ÿ]+", lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), baixa, count=0)


def caixa(v):
    """Desfaz TUDO MAIÚSCULO ou tudo minúsculo. Texto com caixa mista é deixado como está:
    'da Paz' e 'McDonald' já estão certos, e não há como saber mais do que quem digitou."""
    v = espacos(v)
    if v is None:
        return None
    letras = [c for c in v if c.isalpha()]
    if not letras or not (all(c.isupper() for c in letras) or all(c.islower() for c in letras)):
        return v
    return " ".join(_palavra(p, i == 0) for i, p in enumerate(v.split(" ")))


def telefone(v):
    """Qualquer formato brasileiro para E.164 (+55DDNNNNNNNNN). Fora do padrão volta vazio."""
    if vazio(v):
        return None
    texto = str(v).strip()
    d = re.sub(r"\D", "", texto)
    if texto.startswith("+") and not d.startswith("55"):
        return None                # outro país: não vira número brasileiro
    if d.startswith("0"):          # 0 de interurbano: 0DD9NNNNNNNN
        d = d[1:]
    if len(d) in (10, 11):         # sem o código do país
        d = "55" + d
    if not (d.startswith("55") and len(d) in (12, 13)):
        return None
    return "+" + d


def email(v):
    """Minúsculas e os erros de digitação com conserto certo (@@, vírgula no domínio).
    Sem @ não dá para saber onde ele ficava: volta vazio."""
    v = espacos(v)
    if v is None:
        return None
    v = v.lower().replace(" ", "")
    v = re.sub(r"@+", "@", v)
    v = re.sub(r",(?=[a-z]{2,}$)", ".", v)  # 'empresa,example' -> 'empresa.example'
    return v if EMAIL.match(v) else None


def chave_texto(v) -> str | None:
    """Forma de comparação: sem caixa, sem acento de espaço repetido. Só para achar duplicata."""
    v = espacos(v)
    return v.casefold() if v else None


TEXTO = {"accounts": ["name", "city"], "contacts": ["first_name", "last_name"],
         "leads": ["first_name", "last_name", "company"]}


def recuperar_arroba(original: pd.Series, limpo: pd.Series, conta: pd.Series) -> pd.Series:
    """E-mail de contato sem @ volta quando os colegas da mesma conta mostram o domínio.

    'ana.lima.000051alves.example' com colegas em '@alves.example' vira
    'ana.lima.000051@alves.example'. É o que uma pessoa faria olhando a ficha da empresa;
    sem colega com e-mail válido, continua vazio.
    """
    dominio = limpo.dropna().str.split("@").str[1].groupby(conta).agg(
        lambda s: s.mode().iloc[0] if len(s.mode()) == 1 else None)
    out = limpo.copy()
    for i in limpo.index[limpo.isna() & original.notna()]:
        bruto = re.sub(r"\s", "", str(original[i])).lower()
        d = dominio.get(conta[i])
        if d and "@" not in bruto and bruto.endswith(d) and len(bruto) > len(d):
            candidato = bruto[: -len(d)] + "@" + d
            out[i] = candidato if EMAIL.match(candidato) else None
    return out


def padronizar(nome: str, df: pd.DataFrame) -> pd.DataFrame:
    """Aplica as regras às colunas de cada cadastro. Não remove linha nenhuma."""
    df = df.copy()
    for col in TEXTO[nome]:
        df[col] = df[col].map(caixa)
    if "email" in df:
        original = df["email"]
        df["email"] = df["email"].map(email)
        if nome == "contacts":
            df["email"] = recuperar_arroba(original, df["email"], df["account_id"])
    for col in ("phone",):
        if col in df:
            df[col] = df[col].map(telefone)
    for col in df.columns:
        if df[col].dtype == object and col not in TEXTO[nome] + ["email", "phone"]:
            df[col] = df[col].map(lambda v: espacos(v) if isinstance(v, str) else v)
    return df
