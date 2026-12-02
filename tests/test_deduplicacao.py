"""Deduplicação: regras num exemplo pequeno e a medida contra o gabarito do gerador."""
import pandas as pd
import pytest

from migracao import qualidade
from migracao.deduplicacao import agrupar, deduplicar, religar
from migracao.fontes import carregar
from migracao.limpeza import padronizar


def contatos(linhas):
    return pd.DataFrame(linhas, columns=["contact_id", "account_id", "first_name", "last_name", "email", "phone"])


def test_mesmo_email_e_a_mesma_pessoa_e_fica_o_mais_antigo():
    df = contatos([("CON-000002", "ACC-1", "Ana", "Lima", "ana@x.example", "+5511900000001"),
                   ("CON-000009", "ACC-1", "Ana", "Lima", "ana@x.example", None)])
    assert agrupar("contacts", df).to_dict() == {"CON-000002": "CON-000002", "CON-000009": "CON-000002"}


def test_email_vazio_nao_junta_ninguem():
    # o defeito da primeira versão: todo contato sem e-mail virava um só
    df = contatos([("CON-000001", "ACC-1", "Ana", "Lima", None, "+5511900000001"),
                   ("CON-000002", "ACC-2", "Caio", "Reis", None, "+5511900000002"),
                   ("CON-000003", "ACC-3", "Bia", "Dias", float("nan"), "+5511900000003")])
    assert (agrupar("contacts", df) == df.set_index("contact_id").index).all()


def test_sem_email_compara_nome_telefone_e_conta():
    df = contatos([("CON-000001", "ACC-1", "Ana", "Lima", None, "+5511900000001"),
                   ("CON-000005", "ACC-1", "ANA", "Lima ", "ana@x.example", "+5511900000001")])
    assert agrupar("contacts", df)["CON-000005"] == "CON-000001"


def test_sobrevivente_completa_o_que_so_a_copia_tinha():
    df = contatos([("CON-000001", "ACC-1", "Ana", "Lima", "ana@x.example", None),
                   ("CON-000007", "ACC-1", "Ana", "Lima", "ana@x.example", "+5511900000001")])
    unido, _ = deduplicar("contacts", df)
    assert len(unido) == 1
    assert unido.iloc[0]["contact_id"] == "CON-000001" and unido.iloc[0]["phone"] == "+5511900000001"


def test_filho_de_duplicata_aponta_para_o_sobrevivente():
    filhos = pd.DataFrame({"opportunity_id": ["OPP-1", "OPP-2"], "account_id": ["ACC-000090", "ACC-000003"]})
    mapa = pd.Series({"ACC-000090": "ACC-000003", "ACC-000003": "ACC-000003"})
    assert religar(filhos, "account_id", mapa)["account_id"].tolist() == ["ACC-000003", "ACC-000003"]


@pytest.fixture(scope="module")
def origem():
    return carregar()


@pytest.mark.parametrize("nome, reais", [("accounts", 83), ("contacts", 156), ("leads", 400)])
def test_acha_todas_as_duplicatas_sem_juntar_registro_diferente(origem, nome, reais):
    medida = qualidade.deduplicacao(nome, padronizar(nome, origem.bruto[nome]), origem.gabarito)
    assert medida["reais"] == reais
    assert medida["precisao"] == 1.0 and medida["recall"] == 1.0


def test_so_pelo_nome_juntaria_827_empresas_diferentes(origem):
    # é por isso que a regra de conta compara estado, setor, porte e funcionários
    assert qualidade.so_pelo_nome(padronizar("accounts", origem.bruto["accounts"])) == 827
