"""Do cadastro limpo para as colunas do Salesforce, um arquivo por objeto, na ordem de carga.

Os relacionamentos vão pelo id externo (`Account.ID_NovaTech__c`): a Bulk API liga o contato à
conta sem precisar do Id do Salesforce, e carregar de novo atualiza em vez de duplicar.
Dono e produto são os únicos que precisam do Id da org; a carga preenche (`carga.py`).
"""
from dataclasses import dataclass

import pandas as pd

from .deduplicacao import deduplicar, religar
from .fontes import Origem
from .limpeza import PARTICULAS, padronizar

# ordem de carga: ninguém pode apontar para quem ainda não existe
ORDEM = ["User", "Product2", "Account", "Contact", "Lead", "Opportunity", "Assinatura__c"]

CANAL = {"google_ads": "Google Ads", "linkedin_ads": "LinkedIn Ads", "email": "E-mail", "webinar": "Webinar",
         "evento": "Evento", "indicacao": "Indicação", "organico": "Orgânico"}
STATUS_LEAD = {"novo": "Novo", "em_qualificacao": "Em qualificação", "descartado": "Descartado"}
# o campo Setor (Industry) do Salesforce tem valores padrão em inglês; os relatórios agrupam por eles
SETOR = {"Tecnologia": "Technology", "Serviços Financeiros": "Finance", "Varejo": "Retail", "Saúde": "Healthcare",
         "Agronegócio": "Agriculture", "Logística": "Transportation", "Indústria": "Manufacturing",
         "Educação": "Education"}
CARGO = {"analista": "Analista", "coordenador": "Coordenador", "gerente": "Gerente", "diretor": "Diretor",
         "c-level": "C-level"}
TIPO = {"novo_negocio": "Novo negócio", "expansao": "Expansão"}
MOTIVO = {"preço": "Preço", "concorrente": "Concorrente", "sem orçamento": "Sem orçamento",
          "sem resposta": "Sem resposta", "falta de funcionalidade": "Falta de funcionalidade"}
STATUS_ASSINATURA = {"ativa": "Ativa", "cancelada": "Cancelada"}


@dataclass
class Lote:
    """Uma tabela pronta para a Bulk API, mais o que a carga ainda precisa resolver."""
    objeto: str
    dados: pd.DataFrame
    chave: str = "ID_NovaTech__c"   # campo do upsert


def separar_nome(completo: str) -> tuple[str, str]:
    """'Emanuelly da Rocha' -> ('Emanuelly', 'da Rocha'): a partícula vai com o sobrenome."""
    partes = completo.split()
    i = len(partes) - 1
    # "e" fica de fora: em "Santos e Silva" não há divisão certa, e nenhum vendedor tem
    while i > 1 and partes[i - 1].lower() in PARTICULAS - {"e"}:
        i -= 1
    return " ".join(partes[:i]), " ".join(partes[i:])


def _data(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.strftime("%Y-%m-%d").where(s.notna(), None)


def _mapa(s: pd.Series, de_para: dict, campo: str) -> pd.Series:
    """Traduz e falha alto se aparecer valor sem destino: lista restrita recusaria a linha."""
    fora = set(s.dropna()) - set(de_para)
    if fora:
        raise ValueError(f"{campo}: valores sem correspondência no Salesforce: {sorted(fora)}")
    return s.map(de_para)


def _booleano(s: pd.Series, campo: str) -> pd.Series:
    """0/1 ou False/True -> 'false'/'true', e falha alto em qualquer outra coisa.

    A origem exporta 0/1 (int64). Um de-para {True: ..., False: ...} não casa com inteiro no
    pandas 3: devolvia vazio para todos os leads sem erro nenhum, e a org gravou false.
    """
    fora = s[~s.isin([0, 1]) | s.isna()]
    if len(fora):
        raise ValueError(f"{campo}: {len(fora)} valores fora de 0/1: {sorted(map(str, set(fora)))[:5]}")
    return s.astype(int).map({0: "false", 1: "true"})


def preparar(origem: Origem) -> tuple[dict[str, Lote], dict]:
    """Limpa, deduplica, religa e traduz. Devolve os lotes e os números do caminho."""
    b = origem.bruto
    limpos, mapas = {}, {}
    for nome in ("accounts", "contacts", "leads"):
        limpos[nome], mapas[nome] = deduplicar(nome, padronizar(nome, b[nome]))
    contas = limpos["accounts"]
    contatos = religar(limpos["contacts"], "account_id", mapas["accounts"])
    oportunidades = religar(b["opportunities"], "account_id", mapas["accounts"])
    assinaturas = religar(b["subscriptions"], "account_id", mapas["accounts"])
    # lead convertido já é conta, contato e oportunidade: o Salesforce não aceita criar lead
    # "já convertido", e carregá-lo aberto faria o vendedor ligar de novo para um cliente
    leads = limpos["leads"][limpos["leads"]["status"] != "convertido"]

    reps = b["sales_reps"]
    produtos = b["products"]
    nome_produto = produtos.set_index("product_id")["name"]
    canal_da_conta = contas["source_lead_id"].map(b["leads"].set_index("lead_id")["channel"])

    nome, sobrenome = zip(*reps["name"].map(separar_nome))
    usuarios = pd.DataFrame({
        "FederationIdentifier": reps["rep_id"],
        "FirstName": nome,
        "LastName": sobrenome,
        "Email": reps["email"],
        "Alias": reps["email"].str.replace(".", "").str[:8],
        "CommunityNickname": reps["email"].str.split("@").str[0],
        "Title": "Executivo de vendas",
        "Department": "Vendas " + reps["region"],
        "TimeZoneSidKey": "America/Sao_Paulo", "LocaleSidKey": "pt_BR", "LanguageLocaleKey": "pt_BR",
        "EmailEncodingKey": "UTF-8",
        # usuário novo nasce com Salesforce CRM Content ligado, e a Developer Edition tem poucas
        # licenças dele: a criação falhava com LICENSE_LIMIT_EXCEEDED. Vendedor não precisa
        "UserPermissionsSFContentUser": "false",
    })

    produto2 = pd.DataFrame({"ProductCode": produtos["product_id"], "Name": produtos["name"],
                             "Family": produtos["category"].str.capitalize(), "IsActive": "true"})

    # plano e situação saem das assinaturas: plano atual é a plataforma ativa (ou a última)
    ass = assinaturas.assign(produto=assinaturas["product_id"].map(nome_produto),
                             plataforma=assinaturas["product_id"].map(produtos.set_index("product_id")["category"]) == "plataforma")
    plat = ass[ass.plataforma].sort_values(["account_id", "status", "start_date"], ascending=[True, True, False])
    plano = plat.groupby("account_id")["produto"].first()  # 'ativa' vem antes de 'cancelada'
    situacao = ass.groupby("account_id")["status"].agg(lambda s: "Ativo" if (s == "ativa").any() else "Cancelado")

    conta = pd.DataFrame({
        "ID_NovaTech__c": contas["account_id"], "Name": contas["name"],
        "Industry": _mapa(contas["industry"], SETOR, "setor"),
        "BillingCity": contas["city"], "BillingState": contas["state"], "BillingCountry": "Brasil",
        "NumberOfEmployees": contas["employees"], "Porte_da_Empresa__c": contas["company_size"],
        "Plano__c": contas["account_id"].map(plano), "Situacao_do_Cliente__c": contas["account_id"].map(situacao),
        "AccountSource": _mapa(canal_da_conta, CANAL, "origem da conta"),
        "_rep": contas["owner_rep_id"],
    })

    contato = pd.DataFrame({
        "ID_NovaTech__c": contatos["contact_id"], "Account.ID_NovaTech__c": contatos["account_id"],
        "FirstName": contatos["first_name"], "LastName": contatos["last_name"],
        "Email": contatos["email"], "Phone": contatos["phone"],
        "Title": _mapa(contatos["seniority"], CARGO, "cargo"),
        "_rep": contatos["account_id"].map(contas.set_index("account_id")["owner_rep_id"]),
    })

    lead = pd.DataFrame({
        "ID_NovaTech__c": leads["lead_id"], "FirstName": leads["first_name"], "LastName": leads["last_name"],
        "Email": leads["email"], "Phone": leads["phone"], "Company": leads["company"],
        "Industry": _mapa(leads["industry"], SETOR, "setor"), "Title": _mapa(leads["seniority"], CARGO, "cargo"),
        "State": leads["state"], "Country": "Brasil",
        "Porte_da_Empresa__c": leads["company_size"], "Visitas_ao_Site__c": leads["page_views"],
        "Emails_Abertos__c": leads["email_opens"],
        "Participou_de_Webinar__c": _booleano(leads["attended_webinar"], "webinar"),
        "Pediu_Demonstracao__c": _booleano(leads["requested_demo"], "demonstração"),
        "LeadSource": _mapa(leads["channel"], CANAL, "origem do lead"),
        "Status": _mapa(leads["status"], STATUS_LEAD, "status do lead"),
        "_rep": leads["owner_rep_id"],
    })

    itens = b["opportunity_line_items"].assign(produto=lambda d: d["product_id"].map(nome_produto))
    produto_da_op = itens.groupby("opportunity_id")["produto"].first()
    entrada = b["opportunity_stage_history"].groupby("opportunity_id")["entered_date"].max()
    fechada = oportunidades["stage"].str.startswith("Fechada")
    nome_conta = oportunidades["account_id"].map(contas.set_index("account_id")["name"])
    oportunidade = pd.DataFrame({
        "ID_NovaTech__c": oportunidades["opportunity_id"],
        "Account.ID_NovaTech__c": oportunidades["account_id"],
        "Name": nome_conta + " · " + oportunidades["opportunity_id"].map(produto_da_op).fillna(
            oportunidades["type"].map(TIPO)),
        "StageName": oportunidades["stage"],
        "CloseDate": _data(oportunidades["closed_date"].where(fechada, oportunidades["expected_close_date"])),
        "Amount": oportunidades["amount"],
        "Type": _mapa(oportunidades["type"], TIPO, "tipo"),
        "LeadSource": _mapa(oportunidades["account_id"].map(
            pd.Series(canal_da_conta.values, index=contas["account_id"])), CANAL, "origem"),
        "Motivo_da_Perda__c": _mapa(oportunidades["loss_reason"], MOTIVO, "motivo da perda"),
        "Entrou_na_Etapa_em__c": _data(oportunidades["opportunity_id"].map(entrada)),
        "_rep": oportunidades["rep_id"],
    })

    assinatura = pd.DataFrame({
        "ID_NovaTech__c": assinaturas["subscription_id"],
        "Conta__r.ID_NovaTech__c": assinaturas["account_id"],
        "Oportunidade__r.ID_NovaTech__c": assinaturas["opportunity_id"],
        "_produto": assinaturas["product_id"],
        "MRR__c": assinaturas["mrr"], "Inicio__c": _data(assinaturas["start_date"]),
        "Fim__c": _data(assinaturas["end_date"]),
        "Status__c": _mapa(assinaturas["status"], STATUS_ASSINATURA, "status da assinatura"),
    })

    lotes = {
        "User": Lote("User", usuarios, "FederationIdentifier"),
        "Product2": Lote("Product2", produto2, "ProductCode"),
        "Account": Lote("Account", conta), "Contact": Lote("Contact", contato), "Lead": Lote("Lead", lead),
        "Opportunity": Lote("Opportunity", oportunidade), "Assinatura__c": Lote("Assinatura__c", assinatura),
    }
    numeros = {
        "leads_convertidos_fora": int((limpos["leads"]["status"] == "convertido").sum()),
        "duplicatas": {n: int((m != m.index).sum()) for n, m in mapas.items()},
        "limpos": limpos,
    }
    return lotes, numeros
