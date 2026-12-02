# Qualidade dos dados: antes e depois

Gerado por `python -m migracao preparar` a partir do gerador do projeto 01 (seed 42). O CI falha se este arquivo não for o que o código produz hoje.

## 1. Problemas encontrados só olhando os dados

Contagem que qualquer analista faria sem gabarito: linhas com cada problema no cadastro exportado (antes) e no que vai para o Salesforce (depois).

### Contas: 1.736 linhas antes, 1.653 depois

| Problema | Antes | Depois |
| --- | ---: | ---: |
| duplicadas | 83 | 0 |
| caixa errada | 140 | 0 |
| espaço sobrando | 106 | 0 |
| campo vazio | 68 | 66 |

### Contatos: 3.270 linhas antes, 3.114 depois

| Problema | Antes | Depois |
| --- | ---: | ---: |
| duplicadas | 156 | 0 |
| caixa errada | 258 | 0 |
| espaço sobrando | 203 | 0 |
| campo vazio | 129 | 125 |
| e-mail inválido | 63 | 0 |
| e-mail vazio | 0 | 6 |
| telefone fora do padrão | 485 | 0 |

### Leads: 8.400 linhas antes, 8.000 depois

| Problema | Antes | Depois |
| --- | ---: | ---: |
| duplicadas | 400 | 0 |
| caixa errada | 636 | 0 |
| espaço sobrando | 529 | 0 |
| campo vazio | 338 | 320 |
| e-mail inválido | 166 | 0 |
| e-mail vazio | 0 | 52 |
| telefone fora do padrão | 1.263 | 0 |

O que sobra no "depois" é o que **não dá para corrigir sem inventar**: campo que o sistema antigo perdeu (cidade, cargo, setor) e e-mail sem @ cujo domínio nenhum colega da conta mostra. Esses ficam vazios no CRM, e estão contados aqui.

## 2. Limpeza contra o gabarito do gerador

O gerador registra cada sujeira que injetou. A limpeza não vê esse gabarito; ele só mede o resultado.

### Deduplicação

| Cadastro | Duplicatas reais | Achadas | Certas | Precisão | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Contas | 83 | 83 | 83 | 100,00% | 100,00% |
| Contatos | 156 | 156 | 156 | 100,00% | 100,00% |
| Leads | 400 | 400 | 400 | 100,00% | 100,00% |

Só pelo nome, a regra de conta juntaria **827 empresas diferentes** (nomes como "da Paz" se repetem). Por isso ela compara também estado, setor, porte e funcionários.

### Campos iguais à referência, depois da limpeza

| Cadastro | Campo | Iguais |
| --- | --- | ---: |
| Contas | name | 100,00% |
| Contas | city | 96,01% |
| Contatos | first_name | 100,00% |
| Contatos | last_name | 100,00% |
| Contatos | email | 99,81% |
| Contatos | phone | 100,00% |
| Contatos | seniority | 95,99% |
| Leads | first_name | 100,00% |
| Leads | last_name | 100,00% |
| Leads | company | 100,00% |
| Leads | email | 99,35% |
| Leads | phone | 100,00% |
| Leads | industry | 96,00% |

## 3. O que vai para o Salesforce

| Ordem | Objeto | Registros |
| ---: | --- | ---: |
| 1 | Usuários (vendedores) | 15 |
| 2 | Produtos | 8 |
| 3 | Contas | 1.653 |
| 4 | Contatos | 3.114 |
| 5 | Leads | 6.347 |
| 6 | Oportunidades | 1.894 |
| 7 | Assinaturas | 1.289 |

Total: **14.320 registros**. 1.653 leads convertidos ficam de fora: já chegam como conta, contato e oportunidade.
