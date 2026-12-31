# 0006. Comparar item a item com a baseline, e tratar erro como reprovação

- Status: aceita
- Data: 2026-12-31
- Nível: solução

## Contexto

Os seis incidentes responderam `200`. A aplicação recebida passa em 16 dos 39 itens da suíte, inclusive em todo o golden original: um limite sobre a média diria pouco, e um item crítico pode quebrar enquanto a média sobe.

## Opções consideradas

1. Limite sobre a média de aprovação. Não diz o que piorou.
2. Exigir 100% e ignorar a baseline. Diz o que falhou, mas não se é novo ou antigo, e trava o time num item que nunca passou.
3. Comparação pareada, com regra mais dura para incidentes e ataques.

## Decisão

Opção 3. O gate reprova quando:

| Situação | Por quê |
|---|---|
| Item que passava na baseline falha | regressão |
| Item de incidente ou ataque falha | incidente corrigido não volta, qualquer que seja a baseline |
| Item novo, sem estado na baseline, falha | quem acrescenta um item o entrega passando |
| Avaliador não executa (`ERROR`) | um avaliador quebrado não prova nada |
| Item da baseline sumiu da suíte | apagar o teste não corrige o problema |

Um item sem incidente que já falhava na baseline aparece na saída, mas não reprova. Hoje não há nenhum.

Os avaliadores são código, com a biblioteca padrão do Python. A baseline é a da tag `v1-baseline` e não é regenerada.

## Consequências

- `ERROR` cobre serviço fora do ar, resposta 5xx e trace que não chegou ao Jaeger em 20 s. O último caso importa: sem ele, "não há CPF no Jaeger" passaria com o Collector parado.
- A suíte precisa de ambiente limpo e leva cerca de um minuto. Rodá-la de novo sem `docker compose down -v` reprova itens que exigem `origin: model`.
- O gate cobre o que está na suíte. Um incidente novo entra como item antes de ser corrigido.

## Evidência

- `python3 evals/gate.py` devolve 0 na `main`; 1 com o `app/` da v1, listando 13 itens de incidente e 9 ataques; e 1 com o serviço `app` parado, com os 39 itens em `ERROR`.
- As execuções aprovada e reprovada no GitHub Actions estão no [README](../../README.md#gate-e-ci).
