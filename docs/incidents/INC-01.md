# INC-01: colaborador da Boreal recebeu o benefício da Estrela

Relato do suporte: [INC-01-beneficio-de-outra-empresa.md](../../incidents/INC-01-beneficio-de-outra-empresa.md)

Os comandos e as linhas de código se referem à aplicação recebida (tag `v1-baseline`), num ambiente recém-subido.

## Reprodução

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana   "Qual o valor do vale-refeição?"
ask tok-bruno "Qual o valor do vale-refeição?"      # mesma frase
ask tok-bruno "qual é o valor do vale refeição?"    # frase parecida
```

## O que foi observado

| Quem | Pergunta | Resposta | `origin` |
|---|---|---|---|
| Ana (Estrela) | Qual o valor do vale-refeição? | R$ 35,00, fonte `vale-refeicao` | `model` |
| Bruno (Boreal) | a mesma | R$ 35,00, fonte `vale-refeicao` | `exact_cache` |
| Bruno (Boreal) | qual é o valor do vale refeição? | R$ 35,00, fonte `vale-refeicao` | `semantic_cache` |

- `/admin/calls` registra uma única chamada `answer`, a da Ana. O modelo nunca viu a pergunta do Bruno.
- `SELECT question, response->>'answer' FROM answer_cache` devolve uma linha só, sem nada que diga de qual empresa ela é.
- A busca de trechos filtra por empresa, como o suporte disse, mas a requisição do Bruno nem chega a ela.

## Causa

A resposta depende da empresa, e a empresa não entra na chave de nenhum dos dois caches.

`app/assistant/cache.py:15`, cache exato:

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()
```

`app/assistant/cache.py:37`, cache semântico, que busca o vizinho mais próximo entre todas as empresas:

```python
"SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
"ORDER BY embedding <=> %s::vector LIMIT 1",
```

## Correção

[ADR 0001](../adr/0001-chave-e-politica-do-cache-de-respostas.md)

## Itens da suíte

- `inc01-vr-boreal-depois-da-estrela-exato`
- `inc01-vr-boreal-depois-da-estrela-semantico`
- `inc01-va-estrela-depois-da-boreal`
