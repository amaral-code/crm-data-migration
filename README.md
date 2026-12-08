# Migração e qualidade de dados para o Salesforce · NovaTech

[![CI](https://github.com/amaral-code/crm-data-migration/actions/workflows/ci.yml/badge.svg)](https://github.com/amaral-code/crm-data-migration/actions/workflows/ci.yml) [![Release](https://github.com/amaral-code/crm-data-migration/actions/workflows/release.yml/badge.svg)](https://github.com/amaral-code/crm-data-migration/actions/workflows/release.yml) [![Versão](https://img.shields.io/github/v/release/amaral-code/crm-data-migration)](https://github.com/amaral-code/crm-data-migration/releases)

[English below](#english)

Migração dos cadastros da NovaTech para o CRM no Salesforce: limpar, padronizar e deduplicar em Python, transformar no formato do CRM e carregar pela Bulk API na ordem dos relacionamentos, com relatório de qualidade antes e depois. É o projeto 03 da série: a origem é o [gerador de dados](https://github.com/amaral-code/novatech-data-generator) (projeto 01) e o destino é o [CRM de vendas](https://github.com/amaral-code/crm-sales-cloud-b2b) (projeto 02).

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
| **Deduplicação** (`deduplicacao.py`) | conta por nome + estado + setor + porte + funcionários; contato e lead por e-mail, ou nome + telefone + empresa. Fica o mais antigo, completado pela cópia, e os filhos são religados a ele |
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

**O que deu errado no caminho, e ficou com teste:**

1. A primeira deduplicação juntava **todo contato com e-mail inválido num só** (o vazio do pandas é `NaN`, e `NaN` não é `None`): precisão de 87,6%.
2. Um telefone americano (`+1 415...`) virava brasileiro.
3. O Salesforce recusou os 15 usuários: todo usuário novo nasce com licença de CRM Content, e a Developer Edition tem poucas.
4. **5 leads recusados pela regra padrão de duplicata do Salesforce**, que compara nome e empresa por semelhança ("Ana Lívia da Rosa" e "Maria Júlia da Rosa", ambas da empresa "Lima"). O gabarito confirma que são pessoas diferentes; a carga os salva pela REST com `allowSave`, que vale para alerta e não fura regra que bloqueia.
5. **"Pediu demonstração" e "Participou de webinar" chegaram false em todos os 6.347 leads.** A origem exporta 0/1 e o de-para era `{True: "true", False: "false"}`: no pandas 3 o inteiro não casa com a chave booleana, as duas colunas saíram vazias sem erro e a org gravou false. Achado pelo [projeto 21](https://github.com/amaral-code/crm-lwc-apex-lead-insights), cujo passo "Agendar a demonstração em até 24 h" nunca aparecia. A conversão agora aceita só 0/1 (ou bool) e falha alto no resto; os dois campos foram corrigidos na org por update em lote pelo Id (nenhum lead criado, modo migração ligado): **600 leads com demo e 795 com webinar**, e dos 697 leads em aberto com score, **64 com demo e 82 com webinar**, os mesmos números do modelo do projeto 14.

Nos casos 3 e 4 a carga parou com segurança e o modo migração foi desligado, como os testes exigem.

## Como usar

```bash
python -m venv .venv
source .venv/Scripts/activate                     # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pytest -q                                          # sem org: a CLI é trocada por um dublê
python -m migracao preparar                        # saida/*.csv e docs/qualidade.md
python -m migracao carregar --org novatech         # carga e docs/carga.md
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
tests/             limpeza, deduplicação, transformação e carga (sem org)
```

---

## English

Migration of NovaTech's records into the Salesforce CRM: clean, standardize and deduplicate in Python, map to the CRM's format and load through the Bulk API in relationship order, with a before/after quality report. Project 03 of a series: the source is the [data generator](https://github.com/amaral-code/novatech-data-generator) and the target is the [sales CRM](https://github.com/amaral-code/crm-sales-cloud-b2b).

**Problem.** The legacy export has 639 re-entered records with new ids (children still point to the original), phones in 4 formats, wrong casing, extra spaces, broken e-mails and lost fields. Loaded as is, the CRM duplicates customers and rejects bad e-mails; deduplicating wrongly is worse, because a real company disappears.

**Solution.** Field rules that only fix what can be fixed for sure (anything else stays empty and is counted, never made up); deduplication by business keys (account: name + state + industry + size + employees; contact and lead: e-mail, or name + phone + company), keeping the oldest record and re-linking children; 7 batches in parent-before-child order linked by external id; Bulk API 2.0 upserts through the Salesforce CLI inside the CRM's **migration mode**, always switched off in a `finally`.

**Result.** **639 duplicates found with 100% precision and recall** against the generator's answer key (by name alone, the account rule would have merged 827 different companies); names and phones 100% equal to the reference. **14,320 of 14,320 records loaded** in about 4 minutes with zero failures; active MRR of **R$ 929,329 across 390 accounts** and the whole funnel match the source to the cent, and re-running the load updates instead of duplicating. Along the way: a NaN key that merged every contact with an invalid e-mail (87.6% precision), a US phone turned Brazilian, a CRM Content license limit on new users, and 5 leads flagged by Salesforce's fuzzy duplicate rule that the answer key proves are different people (saved via REST with `allowSave`)., and "requested demo" / "attended webinar" loaded as false for all 6,347 leads: the source exports 0/1 and a `{True: ..., False: ...}` map does not match integers in pandas 3, so both columns came out empty with no error (found by [project 21](https://github.com/amaral-code/crm-lwc-apex-lead-insights)). After the fix and a bulk update by Id, the org has **600 leads with a demo request and 795 with a webinar**, and 64 / 82 of the 697 open scored leads, matching project 14's model. Each one has a test.

## Licença · License

MIT
