"""Acha os cadastros repetidos, escolhe quem fica e religa os filhos.

A regra de cada cadastro é a que uma pessoa usaria para dizer "é a mesma empresa" ou "é a
mesma pessoa", sem olhar o id (a duplicata nasce com id novo):

- conta: nome + estado + setor + porte + funcionários. Só o nome não serve: 827 contas
  diferentes da NovaTech repetem o nome de outra ("da Paz", "Silva Ltda.").
- contato e lead: e-mail; sem e-mail válido, nome + sobrenome + telefone + empresa.

Fica o registro mais antigo (menor id: a duplicata é o cadastro refeito depois), completado
com o que só a cópia tinha (cidade, setor, e-mail que só um dos dois tinha válido).
"""
import pandas as pd

from .limpeza import chave_texto

ID = {"accounts": "account_id", "contacts": "contact_id", "leads": "lead_id"}


def _chaves(nome: str, df: pd.DataFrame) -> list[pd.Series]:
    """Uma ou mais chaves por linha; duas linhas são a mesma se baterem em qualquer uma."""
    t = lambda c: df[c].map(chave_texto)

    def junta(*partes):
        # concatenação de colunas inteiras: vazio em qualquer parte deixa a chave vazia (NA + texto
        # = NA), que é o que agrupar() precisa. A versão linha a linha (apply) levava 1,7 s nos leads; esta, 0,13 s
        chave = partes[0].astype("string")
        for p in partes[1:]:
            chave = chave + "|" + p.astype("string")
        return chave
    if nome == "accounts":
        return [junta(t("name"), df["state"], df["industry"], df["company_size"], df["employees"])]
    empresa = df["account_id"] if nome == "contacts" else t("company")
    return [df["email"].where(df["email"].notna(), None),
            junta(t("first_name"), t("last_name"), df["phone"], empresa)]


def agrupar(nome: str, df: pd.DataFrame) -> pd.Series:
    """Devolve, para cada id, o id que sobrevive (ele mesmo quando não é duplicata)."""
    ids = df[ID[nome]].tolist()
    pai = {i: i for i in ids}

    def raiz(i):
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    for chave in _chaves(nome, df):
        primeiro = {}
        for i, k in zip(ids, chave):
            # chave vazia não junta ninguém: sem isso, todo contato com e-mail inválido virava
            # um só (o pandas guarda o vazio como NaN, e NaN não é None)
            if k is None or pd.isna(k):
                continue
            if k in primeiro:
                a, b = raiz(primeiro[k]), raiz(i)
                if a != b:
                    menor, maior = sorted((a, b))
                    pai[maior] = menor
            else:
                primeiro[k] = i
    return pd.Series({i: raiz(i) for i in ids}, name="sobrevivente")


def deduplicar(nome: str, df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Une as duplicatas: uma linha por sobrevivente, campos vazios completados pelas cópias."""
    chave = ID[nome]
    mapa = agrupar(nome, df)
    df = df.assign(_grupo=df[chave].map(mapa)).sort_values(chave)
    unido = df.groupby("_grupo", sort=True).first()  # first() pega o primeiro valor NÃO vazio
    unido[chave] = unido.index
    return unido.reset_index(drop=True)[[c for c in df.columns if c != "_grupo"]], mapa


def religar(df: pd.DataFrame, coluna: str, mapa: pd.Series) -> pd.DataFrame:
    """Aponta a chave estrangeira para o sobrevivente (filho de duplicata não pode ficar órfão)."""
    df = df.copy()
    df[coluna] = df[coluna].map(lambda v: mapa.get(v, v))
    return df
