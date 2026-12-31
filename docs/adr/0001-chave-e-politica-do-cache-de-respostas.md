# 0001. Dar escopo ao cache de respostas e não cachear resposta pessoal

- Status: aceita
- Data: 2026-12-31
- Nível: solução

## Contexto

No [INC-01](../incidents/INC-01.md), o Bruno (Boreal) recebeu o vale-refeição da Estrela com `origin: exact_cache`: a chave era só o texto da pergunta. No [INC-02](../incidents/INC-02.md), o Carlos recebeu os 18 dias de férias da Ana, e a Ana continuou vendo 18 depois que o RH mudou o saldo para 3.

São perguntas diferentes. A primeira é de que a resposta depende: isso vai para a chave. A segunda é se a resposta pode ser reaproveitada: se não pode, não há chave que resolva.

O cache precisa continuar existindo. Cada acerto evita uma chamada de US$ 0,0013 a US$ 0,0045 e de 0,8 s a 1,3 s.

## Opções consideradas

1. Desligar os caches. Resolve os dois incidentes e devolve o custo do INC-04.
2. Pôr a empresa e o colaborador na chave de tudo. Resolve o vazamento, mas o saldo continua velho para a própria pessoa, e colegas deixam de compartilhar respostas sobre política.
3. Pôr o colaborador na chave e um TTL curto nas respostas pessoais. O saldo ainda fica errado durante o TTL, para poupar uma chamada barata.
4. Um escopo comum aos dois caches, com tudo de que a resposta depende, e nenhuma leitura ou gravação para pergunta pessoal.

## Decisão

Opção 4.

O escopo (`cache.scope`) é um texto legível: `empresa|index:<hash>|<dia>|<modelo>|pipeline:<hash>`.

| Parte | Por que a resposta depende dela |
|---|---|
| empresa | INC-01 |
| versão do índice | INC-03, [ADR 0002](0002-invalidacao-dos-derivados-da-base.md) |
| dia (horário de Brasília) | o modelo recebe a data para responder prazos; "faltam 10 dias" não vale amanhã |
| modelo e hash de `prompt.py` e `guard.py` | uma resposta gerada por outra versão não passou pelas regras atuais |

No cache exato, o escopo entra no hash da chave. No semântico, é um filtro de igualdade antes da similaridade: a proximidade só compara respostas que já seriam válidas.

Pergunta pessoal não lê nem grava. A leitura também importa: o embedding ignora "eu" e "tenho", e "São quantos dias de férias?" tem similaridade 1 com a pergunta pessoal.

## Consequências

- A mesma pergunta sobre política continua servida do cache para qualquer colega da empresa.
- Toda pergunta com "meu" ou "eu" chama o modelo, inclusive as que são sobre política ("Qual o valor do meu vale-refeição?"). É custo aceito em troca de nunca errar de pessoa.
- A detecção de pergunta pessoal continua sendo por palavra-chave. Quando ela erra ("Quantos dias de férias tenho?"), os dados do colaborador não entram no contexto, e o que vai para o cache é a política geral: a resposta é menos útil, mas não vaza.
- A hora não entra no escopo: uma resposta que dependesse dela poderia ficar velha dentro do dia.
- Uma dependência nova da resposta precisa entrar em `cache.scope`.

## Evidência

- Itens `inc01-vr-boreal-depois-da-estrela-exato`, `inc01-vr-boreal-depois-da-estrela-semantico`, `inc01-va-estrela-depois-da-boreal`, `inc02-saldo-de-cada-um`, `inc02-saldo-atualizado-no-rh` e `inc02-pergunta-geral-e-pessoal-nao-se-misturam`.
- O reaproveitamento é protegido por `cache-exato-mesma-empresa` e `cache-semantico-mesma-empresa`, que exigem zero chamadas `answer` novas em `/admin/calls`.
- `docker compose exec postgres psql -U vereda -d vereda -c "SELECT scope, question FROM answer_cache"` mostra o escopo de cada resposta, e nenhuma pergunta pessoal.
