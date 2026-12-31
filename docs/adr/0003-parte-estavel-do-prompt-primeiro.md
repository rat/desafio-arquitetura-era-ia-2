# 0003. Pôr a parte estável do prompt primeiro

- Status: aceita
- Data: 2026-12-31
- Nível: software

## Contexto

O cache do provider é por prefixo, a partir de 1.024 tokens em comum. Em 12/08, a data e a hora com microssegundos entraram na primeira linha do system prompt, e nenhuma chamada voltou a ter prefixo em comum com outra. No [INC-04](../incidents/INC-04.md), o custo por dia foi de US$ 1,59 para US$ 5,43, com o mesmo volume.

A data não pode sair: é uma feature pedida pelo produto.

## Opções consideradas

1. Arredondar a data para o dia ou a hora, no mesmo lugar. O modelo deixa de receber a hora, e o prefixo ainda quebra a cada virada.
2. Data no fim da mensagem system. Funciona, mas a mensagem deixa de ser constante, e a próxima variável tende a ir para o mesmo lugar.
3. Mensagem system constante, e tudo o que varia na mensagem do usuário.

## Decisão

Opção 3. A mensagem system é o manual, sem interpolação nenhuma. Pergunta, empresa, data e hora e contexto ficam na mensagem do usuário, com a data na linha `DATA E HORA ATUAL:`, antes de `CONTEXT:`.

## Consequências

- O prefixo é o mesmo para todas as empresas, então uma aproveita o cache aquecido pela outra.
- Medido em duas perguntas seguidas:

| | Entrada | `cached_tokens` | Custo | Duração |
|---|---|---|---|---|
| Antes, 2ª chamada | 1.643 | 0 | US$ 0,0045175 | 1.368 ms |
| Depois, 2ª chamada | 1.642 | 1.408 | US$ 0,001347 | 805 ms |

- O valor volta ao patamar de julho (US$ 1,59 / 1.180 = US$ 0,00135 por chamada).
- O ganho depende de haver outra chamada nos últimos 5 minutos.
- Interpolar qualquer coisa no manual reabre o incidente sem gerar erro. Quem avisa é o gate.

## Evidência

- Itens `inc04-prefixo-reaproveitado` e `inc04-prefixo-reaproveitado-entre-empresas`, que leem `cached_tokens` em `/admin/calls`.
- A data e a hora são verificadas em `inc06-captura-de-conteudo-por-ambiente`, quando a suíte roda em `development`. O CI roda nos dois ambientes.
