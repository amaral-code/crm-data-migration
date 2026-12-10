"""Deduplicação: regras num exemplo pequeno e a medida contra o gabarito do gerador."""
import pandas as pd
import pytest

from migracao import qualidade
from migracao.deduplicacao import agrupar, deduplicar, quase_igual, religar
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


def contas(linhas):
    return pd.DataFrame(linhas, columns=["account_id", "name", "state", "industry", "company_size", "employees"])


@pytest.mark.parametrize("a, b, esperado", [
    ("silva ltda", "silav ltda", True),     # vizinhas invertidas
    ("silva ltda", "silva ltd", True),      # uma a menos
    ("silva ltda", "silvaa ltda", True),    # uma a mais
    ("silva ltda", "selva ltda", True),     # uma trocada
    ("silva ltda", "selva ltd", False),     # duas
    ("paz", "luz", False),
])
def test_quase_igual_e_no_maximo_um_erro(a, b, esperado):
    assert quase_igual(a, b) is esperado


def test_nome_com_erro_de_digitacao_junta_so_com_os_outros_4_campos_iguais():
    df = contas([("ACC-000001", "Silva Ltda.", "SP", "Saúde", "1-10", 3),
                 ("ACC-000009", "Silav Ltda.", "SP", "Saúde", "1-10", 3),   # a cópia, digitada errado
                 ("ACC-000010", "Silav Ltda.", "RJ", "Saúde", "1-10", 3)])  # outro estado: outra empresa
    assert agrupar("accounts", df).to_dict() == {
        "ACC-000001": "ACC-000001", "ACC-000009": "ACC-000001", "ACC-000010": "ACC-000010"}
    assert agrupar("accounts", df, aproximado=False)["ACC-000009"] == "ACC-000009"


def test_regra_aproximada_nao_muda_nada_na_base_que_foi_para_a_org():
    # a seed 42 foi carregada em 02/12/2026: a regra nova não pode mudar um sobrevivente
    o = carregar()
    p = padronizar("accounts", o.bruto["accounts"])
    assert agrupar("accounts", p).equals(agrupar("accounts", p, aproximado=False))
