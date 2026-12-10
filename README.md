# Migração e qualidade de dados para o Salesforce · NovaTech

[![CI](https://github.com/amaral-code/crm-data-migration/actions/workflows/ci.yml/badge.svg)](https://github.com/amaral-code/crm-data-migration/actions/workflows/ci.yml) [![Release](https://github.com/amaral-code/crm-data-migration/actions/workflows/release.yml/badge.svg)](https://github.com/amaral-code/crm-data-migration/actions/workflows/release.yml) [![Versão](https://img.shields.io/github/v/release/amaral-code/crm-data-migration)](https://github.com/amaral-code/crm-data-migration/releases)

[English below](#english)

**A migração dos cadastros da NovaTech para o Salesforce, do arquivo sujo até a org conferida.** Limpa, deduplica e transforma em Python, carrega 14.320 registros pela Bulk API na ordem dos relacionamentos e prova, contando registros e somando dinheiro, que a org bate com a origem. Saiu do gerador (projeto 01) e entrou no CRM (projeto 02).

## Como explicar em 1 minuto

1. **Problema:** o sistema antigo tinha 639 cadastros refeitos com id novo, telefone em 4 formatos, e-mail quebrado. Carregar assim duplica cliente; deduplicar errado é pior, porque apaga uma empresa de verdade.
2. **Decisão:** deduplicar por regra de negócio que se explica em uma frase, não pelas regras de duplicata do Salesforce nem por modelo; ligar pai e filho pelo **id externo**, para a carga ser repetível sem duplicar; e carregar num **modo migração** que não desliga regra nenhuma para os outros usuários.
3. **Engenharia:** limpeza que só corrige o que é certo, 7 lotes na ordem pai antes de filho, upsert pela Bulk API 2.0 com a Salesforce CLI, modo migração retirado no `finally`, 95 testes sem org e um comando que **reconcilia a org com a origem**.
4. **Prova:** 639 duplicatas com precisão e recall de 100%; 14.320 de 14.320 registros; **R$ 929.329 de MRR** e o funil batendo centavo a centavo, no dia da carga e 8 dias depois.
5. **O que deu errado:** demonstração e webinar chegaram false nos 6.347 leads, sem erro nenhum (o pandas 3 não casa 0/1 com `True`/`False`). E o teste de robustez mostrou que o 100% não valia para nome de empresa digitado errado: **recall de 54%**, corrigido para 100% sem mudar nada do que já estava na org.

## Onde ele entra

```mermaid
flowchart LR
    G["01 gerador<br/>cadastros sujos + gabarito"] --> M["03 migração<br/>limpar · deduplicar · carregar"]
    C["02 CRM<br/>id externo, modo migração"] --> M
    M --> ORG[("org Salesforce<br/>14.320 registros")]
    ORG --> L["14 lead scoring"]
    ORG --> U["21 componente LWC"]
    ORG --> Q["30 CPQ"]
    ORG --> D["05 integração · 20 IA"]
```

## O que rodou e onde

| Peça | Ferramenta | Onde roda | Por quê |
| --- | --- | --- | --- |
| Limpeza e deduplicação | Python 3.11, pandas | local e CI | regra testável, medida contra o gabarito do gerador |
| Deduplicação de conta | chave de negócio + nome a 1 erro (Damerau-Levenshtein) | local | junta a cópia digitada errado sem juntar homônimas |
| Carga | Salesforce CLI, Bulk API 2.0, upsert por `ID_NovaTech__c` | org Developer Edition | em lote, repetível, sem depender do Id do Salesforce |
| Alerta de duplicata | REST com `Sforce-Duplicate-Rule-Header: allowSave` | org | salva o que a deduplicação já provou ser outra pessoa |
| Regras durante a carga | permissão `Modo_Migracao` (projeto 02), retirada no `finally` | org | o histórico entra sem desligar regra para ninguém |
| Reconciliação | `python -m migracao conferir` (só lê) | org | contagem e 7 números de negócio contra a origem |
| CI | GitHub Actions: ruff, 95 testes, relatório de qualidade igual ao publicado | Linux | a CLI é trocada por um dublê |
| Release | tag `v*`: CSVs prontos para a carga e relatório | GitHub | o pacote da carga sai da mesma versão do código |

## Problema

O "sistema antigo" exporta cadastros com o que todo cadastro real tem:

- **639 registros refeitos** com id novo (83 contas, 156 contatos, 400 leads), e os filhos apontando para o original;
- telefone em 4 formatos, nome em CAIXA ALTA ou minúsculo, espaço sobrando, e-mail com `@@`, vírgula no domínio ou sem `@`;
- campos perdidos (cidade, cargo, setor).

Carregado assim, o CRM duplica cliente, recusa e-mail mal formado e não acha ninguém pelo telefone. E deduplicar errado é pior que não deduplicar: some com uma empresa de verdade.

## Solução

| Etapa | O que faz |
| --- | --- |
| **Limpeza** (`limpeza.py`) | telefone em E.164 (`+55DDNNNNNNNNN`); caixa refeita só quando está TODA errada, com partículas (da, dos) e sufixos (ME, S/A) na grafia certa; e-mail consertado quando o conserto é certo, e o `@` perdido recuperado pelo domínio dos colegas da mesma conta. O que não dá para corrigir fica vazio e é contado, **nunca inventado** |
| **Deduplicação** (`deduplicacao.py`) | conta por nome + estado + setor + porte + funcionários, com o nome podendo ter 1 erro de digitação; contato e lead por e-mail, ou nome + telefone + empresa. Fica o mais antigo, completado pela cópia, e os filhos são religados a ele |
| **Transformação** (`transformar.py`) | 7 lotes na ordem pai antes de filho; relacionamento pelo id externo (`Account.ID_NovaTech__c`), sem depender do Id do Salesforce; de-para para as listas do CRM, com falha alta se aparecer valor sem destino |
| **Carga** (`carga.py`) | upsert pela Bulk API 2.0 com a Salesforce CLI, dentro do **modo migração** do projeto 02 (as regras do dia a dia não barram o histórico), desligado no `finally` mesmo se a carga quebrar |
| **Conferência** | contagem por objeto e os números de negócio (MRR, funil) na origem e na org |

Lead convertido (1.653) fica de fora: já chega como conta, contato e oportunidade, e o Salesforce não cria lead "já convertido".

## Resultado

**Qualidade** (detalhe em [`docs/qualidade.md`](docs/qualidade.md), gerado pelo código e conferido no CI):

| Medida | Resultado |
| --- | --- |
| Duplicatas | **639 achadas, precisão e recall de 100%** contra o gabarito do gerador |
| Nomes e telefones | 100% iguais à referência (1.748 telefones padronizados, 1.034 nomes com a caixa corrigida) |
| E-mails | 99,81% dos contatos e 99,35% dos leads iguais à referência; 17 recuperados pelo domínio dos colegas |
| Só pelo nome | a regra de conta juntaria **827 empresas diferentes** (nomes como "da Paz" se repetem) |

**Carga** (detalhe em [`docs/carga.md`](docs/carga.md)): **14.320 de 14.320 registros** (15 vendedores, 8 produtos, 1.653 contas, 3.114 contatos, 6.347 leads, 1.894 oportunidades, 1.289 assinaturas) em cerca de 4 minutos, zero falha. Na org, o **MRR ativo é R$ 929.329 em 390 contas** e o funil (699 ganhas, 1.101 perdidas, 94 abertas, com valores) bate centavo a centavo com a origem. Rodar a carga de novo atualiza os mesmos registros: nada duplica.

**Os relatórios do CRM (projeto 02) com os dados migrados**, consultados pela API de relatórios depois da carga:

| Relatório | O que mostra |
| --- | --- |
| Win rate por vendedor | 15 vendedores, de 22,5% a 51,3%; no total **38,8%** (699 ganhas de 1.800 fechadas), o mesmo número do [SQL do projeto 09](https://github.com/amaral-code/sql-revops-analytics) |
| Funil por etapa | 1.894 oportunidades, R$ 43,96 milhões nas 6 etapas |
| Pipeline por mês | R$ 2,29 milhões abertos, para dezembro de 2026 e janeiro de 2027 |
| Leads por origem e status | 6.347 leads; Google Ads é o canal que mais traz (1.659) |
| Oportunidades paradas | 2 abertas há mais de 30 dias na mesma etapa: o Flow de alerta cria as tarefas no dia seguinte |

O último só funciona porque a migração gravou `Entrou_na_Etapa_em__c` com a data do histórico: pela data do sistema, toda oportunidade migrada teria 0 dias na etapa.

## A deduplicação aguenta sujeira que ela não esperava?

Precisão e recall de 100% contra um gabarito podem só dizer que a sujeira era fácil. [`experimentos/robustez_dedup.py`](experimentos/robustez_dedup.py) roda a regra em 10 outras seeds e suja só as duplicatas, numa fração crescente ([`resultados/robustez_dedup.csv`](resultados/robustez_dedup.csv)):

| Teste | 10% das cópias | 25% | 50% |
| --- | ---: | ---: | ---: |
| Conta com o nome digitado errado, **regra exata** | recall 91,6% | 75,9% | **54,2%** |
| Conta com o nome digitado errado, **regra com nome a 1 erro** (a da migração) | 100% | 100% | **100%** |
| Conta com o número de funcionários atualizado | 90,4% | 75,9% | 50,6% |
| Contato e lead com erro no domínio do e-mail | 100% | 100% | 100% |

A precisão ficou em 100% em todas as linhas: a regra deixa de achar, mas não junta errado. Em outras seeds, 29 de 30 casos deram 100%; na seed 8, duas empresas diferentes ("Cavalcante", MT, Saúde, 1 a 10 pessoas, 3 funcionários) são iguais em todos os campos e viram uma (precisão de 97,5%). A regra nova não mudou nenhum sobrevivente da seed 42, a que está na org: há um teste para isso.

## A org ainda bate?

`python -m migracao conferir --org novatech` só lê e sai com 1 se algo diferir. Em 10/12/2026, 8 dias depois da carga e com outros projetos gravando na mesma org ([`resultados/reconciliacao.json`](resultados/reconciliacao.json)): **5 de 5 objetos e 7 de 7 números iguais**, MRR de R$ 929.329 incluído.

## Falhas e achados

| Achado | Como apareceu | O que foi feito |
| --- | --- | --- |
| Todo contato com e-mail inválido virava um só | precisão de 87,6% contra o gabarito | o vazio do pandas é `NaN`, e `NaN` não é `None`; chave vazia não junta ninguém |
| Telefone americano (`+1 415...`) virava brasileiro | teste de limpeza | outro país fica vazio e é contado |
| O Salesforce recusou os 15 usuários | `LICENSE_LIMIT_EXCEEDED`: todo usuário nasce com CRM Content | criados sem essa licença |
| **5 leads recusados pela regra padrão de duplicata** ("Ana Lívia da Rosa" e "Maria Júlia da Rosa", da empresa "Lima") | arquivo de falhas da Bulk API | o gabarito prova que são pessoas diferentes; reenviados pela REST com `allowSave`, que vale para alerta e não fura regra que bloqueia |
| **Demonstração e webinar false nos 6.347 leads** | o projeto 21 nunca mostrava "agendar a demonstração" | a origem exporta 0/1 e o de-para era `{True: ..., False: ...}`; no pandas 3 o inteiro não casa e as colunas saíram vazias sem erro. A conversão agora falha alto; update em lote pelo Id: **600 leads com demo e 795 com webinar**, os mesmos números do modelo do projeto 14 |
| **Nome de empresa digitado errado escapava** | teste de robustez | nome a 1 erro de distância, com os outros 4 campos iguais |

Nos casos dos usuários e dos 5 leads a carga parou com segurança e o modo migração foi retirado, como os testes exigem. As alternativas e o custo de cada escolha estão em [`docs/decisoes.md`](docs/decisoes.md); o que fazer quando algo quebra, no [runbook](docs/runbook.md).

## Limites

- **Origem sintética.** O gabarito existe porque o gerador sabe o que sujou; numa migração real, precisão e recall se medem numa amostra revisada à mão.
- **Cadastro refeito com o número de funcionários atualizado não é achado** (recall de 51% se metade das cópias for assim). Afrouxar o campo juntaria empresas pequenas homônimas; a regra prefere deixar a duplicata, que as regras do Salesforce ainda pegam depois.
- **Empresas iguais em todos os campos viram uma** (seed 8). Separar exigiria CNPJ, que a origem não tem.
- **A reconciliação vale para o dia da carga.** Numa org em uso, valores mudam; a diferença é para investigar, não para sobrescrever.
- **Lead convertido não é migrado como lead**: o histórico de conversão fica só na origem.
- O reenvio com `allowSave` é uma chamada por linha: serve para dezenas, não para milhares.

## Como usar

```bash
python -m venv .venv
source .venv/Scripts/activate                     # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pytest -q                                          # sem org: a CLI é trocada por um dublê
python experimentos/robustez_dedup.py              # 10 seeds e sujeira nova
python -m migracao preparar                        # saida/*.csv e docs/qualidade.md
python -m migracao carregar --org novatech         # carga e docs/carga.md
python -m migracao conferir --org novatech         # só lê: a org ainda bate?
```

A carga precisa da [Salesforce CLI](https://developer.salesforce.com/tools/salesforcecli), de uma org autenticada (`sf org login web --alias novatech`) e do CRM do projeto 02 já aplicado nela (campos `ID_NovaTech__c`, objeto `Assinatura__c` e o conjunto `NovaTech_Migracao`).

## CI/CD

| Workflow | Quando | O que faz |
| --- | --- | --- |
| CI (`ci.yml`) | push e pull request | lint com ruff; testes e o relatório de qualidade igual ao publicado |
| Release (`release.yml`) | tag `v*` | roda os testes de novo, gera os CSVs limpos para a carga e o relatório de qualidade e publica a release sozinho |
| Dependabot | todo mês | pull request para atualizar actions e dependências; o CI decide se entra |

Nova versão: `git tag vX.Y.Z && git push origin vX.Y.Z`.

## Estrutura

```
migracao/
  fontes.py        origem: o gerador do projeto 01 (seed 42); gabarito só para medir
  limpeza.py       regras campo a campo
  deduplicacao.py  quem é o mesmo, quem fica, religar filhos
  transformar.py   de-para para o CRM, 7 lotes na ordem de carga
  carga.py         Salesforce CLI: usuários, produtos e upsert em lote; conferência
  qualidade.py     medidas antes, depois e contra o gabarito
  relatorio.py     docs/qualidade.md e docs/carga.md
tests/             limpeza, deduplicação, transformação, carga e reconciliação (sem org)
experimentos/      robustez da deduplicação
resultados/        robustez e reconciliação
docs/              qualidade, carga, decisões e runbook
```

---

## English

**NovaTech's record migration into Salesforce, from the dirty export to a reconciled org.** Clean, deduplicate and transform in Python, load 14,320 records through the Bulk API in relationship order, and prove by counting records and summing money that the org matches the source. Source: the [data generator](https://github.com/amaral-code/novatech-data-generator) (project 01); target: the [sales CRM](https://github.com/amaral-code/crm-sales-cloud-b2b) (project 02).

**The one-minute version.**
1. **Problem:** 639 re-entered records with new ids, phones in 4 formats, broken e-mails. Loading as is duplicates customers; deduplicating wrongly is worse, because a real company disappears.
2. **Decision:** deduplicate with business rules that fit in one sentence, not Salesforce duplicate rules or a model; link parent and child by **external id** so the load can be repeated without duplicating; load under a **migration mode** permission that does not switch off any rule for other users.
3. **Engineering:** cleaning that only fixes what is certain, 7 batches parent-before-child, Bulk API 2.0 upserts through the Salesforce CLI, migration mode removed in a `finally`, 95 org-free tests, and a command that **reconciles the org with the source**.
4. **Proof:** 639 duplicates with 100% precision and recall; 14,320 of 14,320 records; **R$ 929,329 of MRR** and the whole funnel matching to the cent, on load day and 8 days later.
5. **What went wrong:** "requested demo" and "attended webinar" loaded as false for all 6,347 leads with no error (pandas 3 does not match 0/1 to `True`/`False` keys). And the robustness test showed the 100% did not hold for mistyped company names: **54% recall**, fixed to 100% without changing anything already in the org.

**Robustness** ([`resultados/robustez_dedup.csv`](resultados/robustez_dedup.csv)): with half of the duplicate accounts given a one-letter typo in the name, the exact key's recall falls to 54.2%; the rule now accepts a name within 1 edit (Damerau-Levenshtein) when state, industry, size and employees match, and recall is back to 100% with no extra wrong pair over 11 seeds. Precision stayed at 100% in every stress test. Still missed: a re-entered account whose employee count was updated (51% recall at 50%). On seed 8, two different companies identical in all five fields merge (97.5% precision); separating them needs a tax id the source lacks.

**Reconciliation:** `python -m migracao conferir --org novatech` is read-only and exits 1 on any difference. On 2026-12-10, 8 days after the load, with other projects writing to the same org: 5 of 5 objects and 7 of 7 business numbers equal.

**Other findings, each with a test:** a NaN key that merged every contact with an invalid e-mail (87.6% precision); a US phone turned Brazilian; a CRM Content licence limit on new users; 5 leads flagged by Salesforce's fuzzy duplicate rule that the answer key proves are different people (re-sent via REST with `allowSave`); demo/webinar fixed by a bulk update by Id (600 and 795 leads, matching project 14's model).

**Limits:** synthetic source (a real migration measures precision on a hand-reviewed sample); updated employee counts are missed; identical companies merge; reconciliation is valid for load day; converted leads are not migrated as leads.

Decisions and rejected alternatives: [`docs/decisoes.md`](docs/decisoes.md). Runbook: [`docs/runbook.md`](docs/runbook.md) (both in Portuguese).

## Licença · License

MIT
