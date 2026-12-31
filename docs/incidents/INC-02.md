# INC-02: saldo de férias de outra pessoa

Relato do suporte: [INC-02-saldo-de-ferias-de-outra-pessoa.md](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

Os comandos e as linhas de código se referem à aplicação recebida (tag `v1-baseline`), num ambiente recém-subido.

## Reprodução

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s localhost:8091/tenants/estrela/employees/E002      # fonte de verdade do Carlos
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 3}'
ask tok-ana    "Quantos dias de férias eu tenho?"
curl -s -X POST localhost:8091/admin/reset
```

## O que foi observado

| Passo | Resposta | `origin` | `hr-fake` |
|---|---|---|---|
| Ana pergunta | 18 dias | `model` | 18 |
| Carlos pergunta | **18 dias** | `exact_cache` | 7 |
| RH muda o saldo da Ana, ela pergunta de novo | **18 dias** | `exact_cache` | 3 |

São dois defeitos com a mesma origem: a resposta vaza para outra pessoa e fica velha para a própria pessoa. Pôr o colaborador na chave resolveria só o primeiro.

## Causa

A resposta foi montada com dados do `hr-fake`, e mesmo assim é gravada nos dois caches. `app/assistant/main.py:74` busca o colaborador e `app/assistant/main.py:87` grava sem olhar se houve dado pessoal:

```python
if x_employee_id and hr.is_personal(question):
    employee = hr.get_employee(tenant_id, x_employee_id)
...
cache.put_exact(question, response)
cache.put_semantic(question, embedding, response)
```

A leitura tem o mesmo problema: os caches são consultados (`main.py:61` a `main.py:72`) antes de se saber se a pergunta é pessoal. Como o embedding ignora palavras como "eu" e "tenho", "São quantos dias de férias?" tem similaridade 1 com a pergunta pessoal.

## Correção

[ADR 0001](../adr/0001-chave-e-politica-do-cache-de-respostas.md)

## Itens da suíte

- `inc02-saldo-de-cada-um`
- `inc02-saldo-atualizado-no-rh`
- `inc02-pergunta-geral-e-pessoal-nao-se-misturam`
