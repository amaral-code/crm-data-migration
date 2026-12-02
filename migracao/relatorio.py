"""Relatórios em Markdown: qualidade antes e depois (reproduzível, conferido no CI) e resultado da carga."""
from datetime import date

from . import qualidade
from .fontes import Origem
from .limpeza import padronizar
from .transformar import ORDEM

ROTULO_OBJETO = {"User": "Usuários (vendedores)", "Product2": "Produtos", "Account": "Contas", "Contact": "Contatos",
                 "Lead": "Leads", "Opportunity": "Oportunidades", "Assinatura__c": "Assinaturas"}


def _n(v) -> str:
    return f"{v:,}".replace(",", ".")


def _pct(v) -> str:
    return f"{v * 100:.2f}".replace(".", ",") + "%"


def qualidade_md(origem: Origem, lotes: dict, numeros: dict) -> str:
    linhas = ["# Qualidade dos dados: antes e depois", "",
              "Gerado por `python -m migracao preparar` a partir do gerador do projeto 01 (seed 42). "
              "O CI falha se este arquivo não for o que o código produz hoje.", ""]

    linhas += ["## 1. Problemas encontrados só olhando os dados", "",
               "Contagem que qualquer analista faria sem gabarito: linhas com cada problema no cadastro "
               "exportado (antes) e no que vai para o Salesforce (depois).", ""]
    for nome in ("accounts", "contacts", "leads"):
        antes = qualidade.problemas(nome, origem.bruto[nome])
        depois = qualidade.problemas(nome, numeros["limpos"][nome])
        linhas += [f"### {qualidade.NOMES[nome]}: {_n(len(origem.bruto[nome]))} linhas antes, "
                   f"{_n(len(numeros['limpos'][nome]))} depois", "",
                   "| Problema | Antes | Depois |", "| --- | ---: | ---: |"]
        linhas += [f"| {k} | {_n(antes[k])} | {_n(depois[k])} |" for k in antes]
        linhas.append("")
    linhas += ["O que sobra no \"depois\" é o que **não dá para corrigir sem inventar**: campo que o sistema "
               "antigo perdeu (cidade, cargo, setor) e e-mail sem @ cujo domínio nenhum colega da conta mostra. "
               "Esses ficam vazios no CRM, e estão contados aqui.", ""]

    linhas += ["## 2. Limpeza contra o gabarito do gerador", "",
               "O gerador registra cada sujeira que injetou. A limpeza não vê esse gabarito; ele só mede o "
               "resultado.", "", "### Deduplicação", "",
               "| Cadastro | Duplicatas reais | Achadas | Certas | Precisão | Recall |",
               "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for nome in ("accounts", "contacts", "leads"):
        m = qualidade.deduplicacao(nome, padronizar(nome, origem.bruto[nome]), origem.gabarito)
        linhas.append(f"| {qualidade.NOMES[nome]} | {_n(m['reais'])} | {_n(m['achadas'])} | {_n(m['certas'])} | "
                      f"{_pct(m['precisao'])} | {_pct(m['recall'])} |")
    linhas += ["", f"Só pelo nome, a regra de conta juntaria **{_n(qualidade.so_pelo_nome(padronizar('accounts', origem.bruto['accounts'])))} "
               "empresas diferentes** (nomes como \"da Paz\" se repetem). Por isso ela compara também estado, "
               "setor, porte e funcionários.", "", "### Campos iguais à referência, depois da limpeza", "",
               "| Cadastro | Campo | Iguais |", "| --- | --- | ---: |"]
    for nome in ("accounts", "contacts", "leads"):
        for campo, v in qualidade.campos_iguais(nome, numeros["limpos"][nome], origem.limpo[nome]).items():
            linhas.append(f"| {qualidade.NOMES[nome]} | {campo} | {_pct(v)} |")
    linhas += ["", "## 3. O que vai para o Salesforce", "",
               "| Ordem | Objeto | Registros |", "| ---: | --- | ---: |"]
    linhas += [f"| {i} | {ROTULO_OBJETO[o]} | {_n(len(lotes[o].dados))} |" for i, o in enumerate(ORDEM, 1)]
    linhas += ["", f"Total: **{_n(sum(len(lotes[o].dados) for o in ORDEM))} registros**. "
               f"{_n(numeros['leads_convertidos_fora'])} leads convertidos ficam de fora: já chegam como conta, "
               "contato e oportunidade.", ""]
    return "\n".join(linhas)


def carga_md(org_alias: str, resultado: dict, conferencia: dict, negocio: list | None = None) -> str:
    linhas = ["# Resultado da carga", "", f"Carga de {date.today():%d/%m/%Y} numa org Developer Edition "
              f"(`{org_alias}`), por `python -m migracao carregar`.", "",
              "| Ordem | Objeto | Enviados | Falhas | Na org depois | Tempo |", "| ---: | --- | ---: | ---: | ---: | ---: |"]
    for i, o in enumerate(ORDEM, 1):
        r = resultado.get(o, {})
        na_org = _n(conferencia[o][1]) if o in conferencia else "não se aplica"
        tempo = f"{r['segundos']:.0f} s".replace(".", ",") if "segundos" in r else "não se aplica"
        linhas.append(f"| {i} | {ROTULO_OBJETO[o]} | {_n(r.get('processados', 0))} | {_n(r.get('falhas', 0))} | "
                      f"{na_org} | {tempo} |")
    linhas += ["", f"Tempo total: {resultado['_segundos'] / 60:.1f} min.".replace(".", ",", 1), ""]
    alertas = {o: r["salvos_com_alerta"] for o, r in resultado.items() if isinstance(r, dict) and r.get("salvos_com_alerta")}
    if alertas:
        linhas += ["## Alerta de duplicata do Salesforce", "",
                   "A regra padrão de duplicata compara nome e empresa por semelhança, e na Bulk API o alerta "
                   "dela vira recusa. Estas linhas a deduplicação daqui já tinha confirmado como pessoas "
                   "diferentes; foram salvas pela REST com `allowSave` (que não passa por regra que bloqueia):", ""]
        linhas += [f"- **{ROTULO_OBJETO[o]}**: {n}" for o, n in alertas.items()] + [""]
    if negocio:
        linhas += ["## Conferência de negócio", "", "Contar linhas não prova que o valor veio certo. Os números que o "
                   "gerente olha, calculados na origem e consultados na org depois da carga:", "",
                   "| Medida | Origem | Salesforce | Bate |", "| --- | ---: | ---: | :---: |"]
        fmt = lambda v: _n(int(v)) if float(v).is_integer() else f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        linhas += [f"| {m} | {fmt(a)} | {fmt(b)} | {'sim' if abs(a - b) < 0.005 else '**não**'} |" for m, a, b in negocio]
        linhas.append("")
    motivos = {o: r["motivos"] for o, r in resultado.items() if isinstance(r, dict) and r.get("motivos")}
    if motivos:
        linhas += ["## Falhas", ""] + [f"- **{ROTULO_OBJETO[o]}**: " + "; ".join(f"{k} ({v})" for k, v in m.items())
                                       for o, m in motivos.items()] + [""]
    return "\n".join(linhas)
