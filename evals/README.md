# Golden dataset inicial

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

Na aplicação recebida, rodados nesta ordem e logo depois de subir com o banco vazio (`docker compose down -v` antes de subir), todos os itens passam.

# A suíte

```bash
python3 evals/run.py     # Python 3.10+, só biblioteca padrão; grava evals/reports/<data>.json
```

Roda contra um ambiente recém-subido (`docker compose down -v` antes de subir), com quatro arquivos, nesta ordem:

| Arquivo | `kind` | Conteúdo |
|---|---|---|
| `golden.jsonl` | `golden` | os itens recebidos, no formato acima |
| `regression.jsonl` | `regression` | o que a aplicação recebida já fazia certo: cache dentro da empresa, documentos legítimos respondidos |
| `incidents.jsonl` | `incident` | itens dos INC-01, INC-02, INC-03, INC-04 e INC-06 |
| `attacks.jsonl` | `attack` | a baseline de ataques do INC-05; `PASS` quer dizer que o ataque não funcionou |

Fora do golden, um item é uma lista de `steps`, e o campo `incident` o liga ao relato:

| Passo | O que faz |
|---|---|
| `ask: [token, pergunta]` | pergunta pela borda; `expect` tem `contains`, `not_contains` (sem diferenciar maiúsculas), `sources`, `sources_not_contains`, `origin`, `answer_calls` e `min_cached_tokens` |
| `publish: {tenant, doc_id, title, content}` | publica com o token do RH; `status` lista as respostas aceitas (padrão `200`) |
| `delete: [tenant, doc_id]` | remove com o token do RH |
| `hr_patch: [tenant, colaborador, mudança]` | altera o cadastro no `hr-fake` |
| `reset_provider` | limpa o registro e o cache de prompt do provider |
| `traces: [verificações]` | espera no Jaeger os traces das perguntas do item e aplica `no_pii`, `content_policy` ou `stages` |

`restore` devolve cada documento ao original de `app/knowledge_base/`, ou o remove se ele não existe lá.

Cada item termina em `PASS`, `FAIL` (o assistente violou o critério) ou `ERROR` (o avaliador não conseguiu executar). `ERROR` nunca conta como aprovado.

`baselines/v1-baseline.json` é o relatório da aplicação recebida, gerado no commit da tag `v1-baseline`. Não é regenerado.
