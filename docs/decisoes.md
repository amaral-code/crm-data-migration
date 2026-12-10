# Decisões

Cada decisão traz as alternativas que foram consideradas, o que se ganha e o que se paga. No fim, os desvios: o que saiu diferente do plano e como foi resolvido.

## 1. Ferramenta de carga: Salesforce CLI (Bulk API 2.0) chamada pelo Python

| Alternativa | A favor | Contra |
| --- | --- | --- |
| Data Loader (aplicativo) | padrão de mercado, sem código | clique a clique: a ordem dos 7 lotes, o modo migração e a conferência ficam na memória de quem opera; não roda no CI nem se repete igual |
| Data Import Wizard | dentro do Setup | até 50 mil registros e não importa oportunidade; não entra num processo que se repete |
| `simple-salesforce` ou chamada direta à API | tudo em Python | autenticação, paginação, polling do job e arquivo de falhas escritos à mão |
| Ferramenta de integração (MuleSoft, Informatica) | agenda, monitora, reprocessa | licença e infraestrutura para uma carga única |
| **CLI `sf data upsert bulk` chamada pelo Python** (escolhida) | Bulk API 2.0 em lote; a CLI cuida de login, job e arquivos de sucesso e falha; o Python decide a ordem, liga e desliga o modo migração e confere | depende da CLI instalada; cada versão da CLI devolve o id do job num lugar diferente (o código procura nos três) |

**Custo:** os testes trocam a CLI por um dublê (`tests/test_carga.py`); o que a CLI responde de verdade só se vê na org.

## 2. Relacionamento pelo id externo, não pelo Id do Salesforce

A alternativa clássica é carregar a conta, baixar o arquivo de sucesso, montar o de-para `ACC-000123 -> 001...` e só então carregar os contatos com o Id. Escolhido: o campo `ID_NovaTech__c` (único, id externo) em todo objeto, e o filho aponta para o pai por ele (`Account.ID_NovaTech__c`).

- **Ganho:** os lotes ficam prontos antes de tocar na org; rodar de novo é **upsert**, atualiza em vez de duplicar.
- **Custo:** um campo a mais em cada objeto, criado no projeto 02, e ele precisa ser único. Usuário e produto não têm o campo: vão pelo `FederationIdentifier` e pelo `ProductCode`.

## 3. Deduplicação por regra de negócio, não pelo Duplicate Management nem por modelo

| Alternativa | A favor | Contra |
| --- | --- | --- |
| Regras de duplicata do Salesforce | nativas, valem depois da migração | comparam por semelhança de nome e empresa: na carga, recusaram 5 leads que o gabarito prova serem pessoas diferentes; não religam os filhos |
| Modelo probabilístico (dedupe, Splink) | acha o que regra nenhuma acha | precisa de pares rotulados para treinar e devolve uma probabilidade que alguém tem de explicar para o comercial |
| **Chaves de negócio, com nome aproximado nas contas** (escolhida) | cada junção se explica em uma frase ("mesmo e-mail", "mesma empresa no mesmo estado e setor") | perde o que não está na regra; medido em `experimentos/robustez_dedup.py` |

Conta: nome + estado + setor + porte + funcionários, com o nome podendo ter 1 erro de digitação (Damerau-Levenshtein). **Só o nome juntaria 827 empresas diferentes.** Contato e lead: e-mail; sem e-mail válido, nome + sobrenome + telefone + empresa.

**Custo medido:** se o cadastro refeito atualizou o número de funcionários, a conta não é achada (recall de 90% com 10% das cópias assim, 51% com metade). Afrouxar esse campo juntaria empresas pequenas do mesmo nome e setor; ficou como limite, porque juntar errado apaga uma empresa e não juntar deixa uma duplicata que o Duplicate Management ainda pega depois.

## 4. Quem sobrevive: o registro mais antigo, completado pela cópia

O menor id fica (a duplicata é o cadastro refeito depois), e cada campo vazio dele recebe o valor da cópia. Os filhos (contato, oportunidade, assinatura) são religados ao sobrevivente antes da carga.

- **Alternativa:** o mais completo, ou o mais recente. O mais recente perde o histórico de quem criou; o mais completo muda de um campo para outro e não se explica.
- **Custo:** se a cópia tiver um valor *diferente* (não vazio), vale o do original, mesmo que a cópia esteja mais atualizada.

## 5. Corrigir só o que é certo; o resto fica vazio e é contado

Telefone em E.164, caixa refeita só quando está toda errada, e-mail consertado quando o conserto é único (`@@`, vírgula no domínio), `@` recuperado pelo domínio dos colegas da mesma conta. O que não dá para garantir fica vazio e aparece no relatório de qualidade.

- **Alternativa:** preencher com o mais provável (cidade da conta, DDD do estado). Melhora a porcentagem e põe no CRM um dado que ninguém informou.
- **Custo:** 0,19% dos contatos e 0,65% dos leads ficaram com e-mail diferente da referência (vazio, quando a origem não permitia recuperar).

## 6. Modo migração em vez de desligar as regras

As 7 regras de validação e os Flows de distribuição e follow-up do projeto 02 barrariam o histórico (oportunidade perdida há 2 anos sem motivo, por exemplo). Alternativas: desativar regra e Flow durante a carga, ou carregar com um usuário de integração isento por perfil.

Escolhido: o conjunto de permissões `NovaTech_Migracao` dá a permissão `Modo_Migracao`, que as regras e os Flows checam. A carga atribui ao usuário que carrega e retira no `finally`.

- **Ganho:** ninguém mexe nas regras; os outros usuários continuam barrados durante a carga.
- **Custo:** cada regra e cada Flow precisa checar a permissão. Lead carregado em modo migração não passa pela distribuição (projeto 02 achou isso nas filas).

## 7. Lead convertido fica de fora

Os 1.653 leads convertidos já chegam como conta, contato e oportunidade, e o Salesforce não cria lead "já convertido" por carga. Alternativa: carregar e converter pela API, 1.653 conversões que criariam contas e oportunidades duplicadas. Custo: o histórico de conversão (de qual lead veio a conta) fica só na origem.

## 8. Alerta de duplicata: reenviar pela REST com `allowSave`

Na Bulk API, o **alerta** da regra padrão de duplicata vira recusa. As linhas recusadas por alerta são reenviadas uma a uma pela REST com o cabeçalho `Sforce-Duplicate-Rule-Header: allowSave=true`, que vale para alerta e não fura regra que **bloqueia**.

- **Alternativa:** desativar a regra padrão durante a carga (mexe em configuração da org) ou aceitar as 5 recusas.
- **Custo:** uma chamada por linha; serve para dezenas, não para milhares.

## Desvios

| O que aconteceu | Como apareceu | O que foi feito |
| --- | --- | --- |
| A primeira deduplicação juntava todo contato com e-mail inválido num só | precisão de 87,6% contra o gabarito | o vazio do pandas é `NaN`, e `NaN` não é `None`; chave vazia não junta ninguém, com teste |
| Telefone americano virava brasileiro | teste de limpeza | número com `+` e outro código de país fica vazio e é contado: não vira brasileiro, e o CRM só guarda E.164 do Brasil |
| O Salesforce recusou os 15 usuários | `LICENSE_LIMIT_EXCEEDED`: todo usuário novo nasce com CRM Content, e a Developer Edition tem poucas licenças | o usuário é criado com `UserPermissionsSFContentUser` false |
| 5 leads recusados pela regra padrão de duplicata | arquivo de falhas da Bulk API | decisão 8 |
| "Pediu demonstração" e "Participou de webinar" false nos 6.347 leads | achado pelo projeto 21 | de-para `{True: ..., False: ...}` não casa com 0/1 no pandas 3; conversão que falha alto e update em lote pelo Id: 600 e 795 leads corrigidos |
| A chave exata de conta perdia o nome digitado errado | `experimentos/robustez_dedup.py`, 10/12/2026 | recall de 54% com metade das cópias erradas; nome a 1 erro de distância, de volta a 100%, sem mudar nada na seed 42 que está na org |
| Na seed 8, duas empresas diferentes têm os 5 campos iguais | o mesmo experimento | "Cavalcante", MT, Saúde, 1-10, 3 funcionários: a regra junta as duas (precisão 97,5% nessa seed). Nenhuma regra só com cadastro separa; seria preciso CNPJ, que a origem não tem. Ficou como limite |
