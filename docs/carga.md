# Resultado da carga

Carga de 02/12/2026 numa org Developer Edition (`novatech`), por `python -m migracao carregar`.

| Ordem | Objeto | Enviados | Falhas | Na org depois | Tempo |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Usuários (vendedores) | 15 | 0 | não se aplica | não se aplica |
| 2 | Produtos | 8 | 0 | não se aplica | não se aplica |
| 3 | Contas | 1.653 | 0 | 1.653 | 35 s |
| 4 | Contatos | 3.114 | 0 | 3.114 | 48 s |
| 5 | Leads | 6.347 | 0 | 6.347 | 65 s |
| 6 | Oportunidades | 1.894 | 0 | 1.894 | 49 s |
| 7 | Assinaturas | 1.289 | 0 | 1.289 | 18 s |

Tempo total: 4,1 min.

## Conferência de negócio

Contar linhas não prova que o valor veio certo. Os números que o gerente olha, calculados na origem e consultados na org depois da carga:

| Medida | Origem | Salesforce | Bate |
| --- | ---: | ---: | :---: |
| MRR ativo (soma das assinaturas ativas) | 929.329 | 929.329 | sim |
| Contas com MRR ativo | 390 | 390 | sim |
| Fechada Ganha: quantidade | 699 | 699 | sim |
| Fechada Ganha: valor | 15.924.486 | 15.924.486 | sim |
| Fechada Perdida: quantidade | 1.101 | 1.101 | sim |
| Fechada Perdida: valor | 25.738.020 | 25.738.020 | sim |
| Oportunidades abertas | 94 | 94 | sim |
