"""Os lotes que vão para o Salesforce: integridade, campos obrigatórios e valores aceitos pelo CRM."""
import pandas as pd
import pytest

from migracao.fontes import carregar
from migracao.transformar import ORDEM, _booleano, _mapa, preparar, separar_nome

# listas restritas do CRM do projeto 02 (amaral-code/crm-sales-cloud-b2b): valor fora delas
# faz a Bulk API recusar a linha inteira
CRM = {
    ("Lead", "Status"): {"Novo", "Em qualificação", "Descartado", "Convertido"},
    ("Lead", "LeadSource"): {"Google Ads", "LinkedIn Ads", "E-mail", "Webinar", "Evento", "Indicação", "Orgânico"},
    ("Opportunity", "StageName"): {"Qualificação", "Descoberta", "Proposta", "Negociação", "Fechada Ganha",
                                   "Fechada Perdida"},
    ("Opportunity", "Type"): {"Novo negócio", "Expansão"},
    ("Opportunity", "Motivo_da_Perda__c"): {"Preço", "Concorrente", "Sem orçamento", "Sem resposta",
                                            "Falta de funcionalidade"},
    ("Account", "Porte_da_Empresa__c"): {"1-10", "11-50", "51-200", "201-1000", "1000+"},
    ("Lead", "Porte_da_Empresa__c"): {"1-10", "11-50", "51-200", "201-1000", "1000+"},
    ("Account", "Plano__c"): {"NovaCRM Starter", "NovaCRM Pro", "NovaCRM Enterprise"},
    ("Account", "Situacao_do_Cliente__c"): {"Ativo", "Cancelado"},
    ("Assinatura__c", "Status__c"): {"Ativa", "Cancelada"},
}
OBRIGATORIOS = {"Account": ["Name"], "Contact": ["LastName"], "Lead": ["LastName", "Company"],
                "Opportunity": ["Name", "StageName", "CloseDate"], "Assinatura__c": ["Conta__r.ID_NovaTech__c"],
                "User": ["LastName", "Email", "Alias"], "Product2": ["Name"]}


@pytest.fixture(scope="module")
def lotes():
    return preparar(carregar())


def test_quantidade_por_objeto(lotes):
    lote, numeros = lotes
    assert {k: len(lote[k].dados) for k in ORDEM} == {
        "User": 15, "Product2": 8, "Account": 1653, "Contact": 3114, "Lead": 6347, "Opportunity": 1894,
        "Assinatura__c": 1289}
    # 8.000 leads da referência menos os 1.653 já convertidos em conta
    assert numeros["leads_convertidos_fora"] == 1653


@pytest.mark.parametrize("objeto", ORDEM)
def test_chave_do_upsert_unica_e_cabe_no_campo(lotes, objeto):
    lote = lotes[0][objeto]
    chave = lote.dados[lote.chave]
    assert chave.notna().all() and not chave.duplicated().any()
    assert chave.str.len().max() <= 20  # ID_NovaTech__c é Texto(20)


@pytest.mark.parametrize("objeto, coluna, pai", [
    ("Contact", "Account.ID_NovaTech__c", "Account"),
    ("Opportunity", "Account.ID_NovaTech__c", "Account"),
    ("Assinatura__c", "Conta__r.ID_NovaTech__c", "Account"),
    ("Assinatura__c", "Oportunidade__r.ID_NovaTech__c", "Opportunity"),
])
def test_nenhum_filho_orfao(lotes, objeto, coluna, pai):
    # pai carregado antes (ORDEM) e presente no lote: a Bulk API acha pelo id externo
    lote = lotes[0]
    assert ORDEM.index(pai) < ORDEM.index(objeto)
    assert lote[objeto].dados[coluna].isin(set(lote[pai].dados["ID_NovaTech__c"])).all()


@pytest.mark.parametrize("objeto, campo", sorted(CRM))
def test_valores_aceitos_pelas_listas_do_crm(lotes, objeto, campo):
    usados = set(lotes[0][objeto].dados[campo].dropna())
    assert usados <= CRM[(objeto, campo)], usados - CRM[(objeto, campo)]


@pytest.mark.parametrize("objeto", sorted(OBRIGATORIOS))
def test_campos_obrigatorios_preenchidos(lotes, objeto):
    dados = lotes[0][objeto].dados
    assert dados[OBRIGATORIOS[objeto]].notna().all().all()


def test_numeros_cabem_nos_campos(lotes):
    lead = lotes[0]["Lead"].dados
    assert lead["Visitas_ao_Site__c"].max() <= 9999 and lead["Emails_Abertos__c"].max() <= 9999  # Número(4, 0)


def test_dono_vem_dos_15_vendedores(lotes):
    lote = lotes[0]
    vendedores = set(lote["User"].dados["FederationIdentifier"])
    for objeto in ("Account", "Contact", "Lead", "Opportunity"):
        assert lote[objeto].dados["_rep"].isin(vendedores).all()


def test_entrada_na_etapa_nao_e_depois_do_fechamento(lotes):
    op = lotes[0]["Opportunity"].dados
    fechadas = op[op["StageName"].str.startswith("Fechada")]
    assert (fechadas["Entrou_na_Etapa_em__c"] <= fechadas["CloseDate"]).all()


@pytest.mark.parametrize("completo, partes", [
    ("Emanuelly da Rocha", ("Emanuelly", "da Rocha")),
    ("Ana Julia Jesus", ("Ana Julia", "Jesus")),
    ("Benicio Sá", ("Benicio", "Sá")),
    ("Maria dos Santos", ("Maria", "dos Santos")),
])
def test_separar_nome(completo, partes):
    assert separar_nome(completo) == partes


def test_valor_sem_destino_falha_antes_da_carga():
    with pytest.raises(ValueError, match="sem correspondência"):
        _mapa(pd.Series(["preço", "outro motivo"]), {"preço": "Preço"}, "motivo da perda")


def test_webinar_e_demonstracao_chegam_como_true_false(lotes):
    # a origem exporta 0/1 (int64), não bool: um de-para {True: ..., False: ...} devolvia vazio
    # para os 6.347 leads, e a org ficou com os dois campos false em todos
    o = carregar()
    lead = lotes[0]["Lead"].dados.set_index("ID_NovaTech__c")
    bruto = o.bruto["leads"].set_index("lead_id").loc[lead.index]
    for campo, coluna in (("Participou_de_Webinar__c", "attended_webinar"),
                          ("Pediu_Demonstracao__c", "requested_demo")):
        assert set(lead[campo]) == {"true", "false"}
        assert ((lead[campo] == "true") == (bruto[coluna] == 1)).all()


@pytest.mark.parametrize("valores", [[0, 1, 1], [False, True, True]])
def test_booleano_aceita_inteiro_ou_bool(valores):
    assert _booleano(pd.Series(valores), "demo").tolist() == ["false", "true", "true"]


def test_booleano_fora_de_0_1_falha_antes_da_carga():
    with pytest.raises(ValueError, match="demo"):
        _booleano(pd.Series([0, 2, None]), "demo")
