# INC-03: benefício revogado continua sendo oferecido

Relato do suporte: [INC-03-politica-revogada.md](../../incidents/INC-03-politica-revogada.md)

Os comandos e as linhas de código se referem à aplicação recebida (tag `v1-baseline`), num ambiente recém-subido.

## Reprodução

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"              # pergunta já feita
ask tok-ana    "Como funciona o auxílio academia da empresa?"   # pergunta nova
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT tenant_id, doc_id, ordinal FROM chunks WHERE doc_id = 'auxilio-academia'"
```

## O que foi observado

- A remoção responde `200` com `"indexed": []` e o documento some da lista.
- Pergunta já feita: R$ 80,00, citando `auxilio-academia`, `origin: exact_cache`.
- Pergunta nova: R$ 80,00, citando `auxilio-academia`, `origin: model`. O modelo recebeu o trecho: não é só cache.
- No banco, `documents` tem 0 linhas do documento e `chunks` ainda tem 2.
- O mesmo vale para uma nova versão: com o auxílio home office publicado como R$ 200,00, a pergunta já feita segue em R$ 150,00 (`exact_cache`).

## Causa

São duas causas, e corrigir uma só deixa metade do incidente.

1. O índice não trata remoção. `app/assistant/knowledge.py:87`, em `reindex`, percorre só os documentos que existem. Um documento alterado passa pelo `DELETE FROM chunks`; um que deixou de existir nunca entra no laço:

```python
for doc_id, title, content, doc_hash in documents:
    if indexed.get(doc_id) == doc_hash:
        ...
    conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
```

2. As respostas guardadas não dependem da versão da base. Nada em `app/assistant/cache.py` muda quando a base muda, nem `app/assistant/main.py:104` a `main.py:122` tocam nos caches.

## Correção

[ADR 0002](../adr/0002-invalidacao-dos-derivados-da-base.md)

## Itens da suíte

- `inc03-revogado-pergunta-ja-feita`
- `inc03-revogado-pergunta-nova`
- `inc03-nova-versao-pergunta-ja-feita`
