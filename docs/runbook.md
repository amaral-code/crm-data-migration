# Runbook

O que fazer quando a migração, ou a org depois dela, sai do esperado. Os comandos rodam na raiz do repositório, com a org autenticada como `novatech`.

## A org ainda bate com a origem?

```bash
python -m migracao conferir --org novatech
```

Só lê. Compara a contagem dos 5 objetos com `ID_NovaTech__c` e 7 números de negócio (MRR ativo, contas com MRR, ganhas e perdidas em quantidade e valor, abertas). Sai com 1 e lista o que diferiu; a rodada fica em `resultados/reconciliacao.json`.

**Se diferir:**

| O que diferiu | Causa provável | O que fazer |
| --- | --- | --- |
| contagem menor | alguém apagou registros | a lixeira guarda por 15 dias: `SELECT Id FROM Lead WHERE IsDeleted = true ALL ROWS`; restaure pelo Setup. Depois disso, rode a carga de novo: o upsert recria só o que falta |
| contagem maior | registro criado à mão com `ID_NovaTech__c` | ache pelo id que não existe na origem; o campo é só da migração |
| MRR ou valores | assinatura ou oportunidade editada depois da carga | normal numa org em uso: a reconciliação vale para o dia da carga. Registre a data e o que mudou antes de corrigir qualquer coisa |

## Rodar a carga de novo

```bash
python -m migracao carregar --org novatech
```

Upsert pelo id externo: atualiza os mesmos registros, **não duplica**. Mas sobrescreve o que foi editado na org depois da carga pelos valores da origem. Numa org em uso, carregue só o objeto que precisa, a partir de `saida/carga/NN_Objeto.csv` (o arquivo com dono e produto já trocados pelo Id da org).

## A carga parou no meio

O modo migração é retirado no `finally`. Confira mesmo assim:

```bash
sf data query --target-org novatech --query "SELECT Assignee.Username FROM PermissionSetAssignment WHERE PermissionSet.Name = 'NovaTech_Migracao'"
```

Se aparecer alguém, retire apagando a atribuição pelo Id: `sf data delete record --sobject PermissionSetAssignment --record-id ...` (é o que o `finally` faz). Com o modo ligado, as regras de validação não valem para essa pessoa.

Depois, rode a carga de novo: os lotes que já entraram são atualizados, os que faltam são criados.

## Linhas recusadas

Os arquivos de sucesso e falha de cada job ficam em `saida/carga/`. A coluna `sf__Error` diz o motivo.

| Motivo | O que fazer |
| --- | --- |
| `DUPLICATES_DETECTED` | já tratado: reenviado pela REST com `allowSave`. Se sobrou, é regra que **bloqueia**; decida se a regra ou a deduplicação está certa antes de forçar |
| `FIELD_CUSTOM_VALIDATION_EXCEPTION` | o modo migração não estava ligado, ou uma regra nova não checa `$Permission.Modo_Migracao` |
| `INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST` | valor da origem sem de-para. A transformação já falha alto nesses casos; se chegou à org, o conjunto de valores mudou no CRM |
| `LICENSE_LIMIT_EXCEEDED` em usuário | a org ficou sem licença; o usuário já é criado sem CRM Content |

## Uma duplicata entrou, ou uma empresa sumiu

1. Ache o par na origem e rode `agrupar` com ele (`migracao/deduplicacao.py`). A regra está no topo do arquivo, em uma frase por cadastro.
2. Se é falha da regra, escreva o caso como teste antes de mudar a regra.
3. Rode `python experimentos/robustez_dedup.py`: a mudança não pode baixar a precisão em nenhuma das 10 seeds.
4. Na org, junte as duas contas pelo **Merge** do Salesforce, que religa contatos e oportunidades. Empresa juntada por engano não tem volta pela carga: o registro apagado vai para a lixeira.

## Um campo veio vazio ou errado em todos os registros

Foi o que aconteceu com demonstração e webinar. Compare a coluna em `saida/NN_Objeto.csv` com a origem; se a transformação errou, corrija com teste e atualize **só aquele campo** por Id em lote (exporte `Id, ID_NovaTech__c`, junte com o valor certo, `sf data update bulk`), com o modo migração ligado. Não rode a carga inteira de novo.
