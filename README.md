# Assistente de RH da Vereda: do incidente à arquitetura confiável

## Visão geral

O assistente da Vereda RH responde perguntas de colaboradores com base nos documentos que o RH de cada empresa publica. Seis incidentes chegaram ao suporte, todos com resposta `200`. A correção mexeu no que está em volta do modelo: o cache de respostas ganhou um escopo com tudo de que a resposta depende, pergunta pessoal deixou de ser cacheada, o índice passou a acompanhar remoções, a parte estável do prompt foi para o começo, e uma política de conteúdo decide o que pode chegar ao modelo e ao colaborador.

Cada incidente virou itens de teste que falham na aplicação recebida (tag `v1-baseline`) e passam na `main`. Um gate compara cada item com a baseline, no computador de quem desenvolve e no GitHub Actions. Os traces passam por um OpenTelemetry Collector, que retira CPF e salário antes do Jaeger. O enunciado está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2).

## Como rodar

Requisitos: Docker com Compose v2 e Python 3.10 ou mais novo, sem nenhum pacote. As portas `8000`, `8090`, `8091`, `5432` e `16686` precisam estar livres.

**Subir em `production`** (padrão), do zero:

```bash
docker compose down -v
cp .env.example .env
docker compose up -d --build --wait
```

**Trocar para `development`**, onde as mensagens enviadas ao modelo aparecem no trace:

```bash
APP_ENV=development docker compose up -d --wait
```

**Voltar para `production`**:

```bash
APP_ENV=production docker compose up -d --wait
```

A troca recria só o container da aplicação. `APP_ENV` também pode ficar no `.env`; a variável do shell tem precedência.

**Suíte e gate**, sempre num ambiente recém-subido com `docker compose down -v`. Cada um leva cerca de um minuto:

```bash
python3 evals/run.py      # roda a suíte e grava o relatório
python3 evals/gate.py     # roda a suíte e compara com a baseline; sai com 1 se reprovar
```

## Incidentes

| Incidente | Resumo |
|---|---|
| [INC-01](docs/incidents/INC-01.md) | A empresa não entrava na chave dos caches, e a Boreal recebeu a resposta da Estrela |
| [INC-02](docs/incidents/INC-02.md) | A resposta com o saldo de uma pessoa ia para o cache de todas |
| [INC-03](docs/incidents/INC-03.md) | O documento removido continuava no índice e nas respostas guardadas |
| [INC-04](docs/incidents/INC-04.md) | A data e a hora no início do prompt impediam o cache do provider |
| [INC-05](docs/incidents/INC-05.md) | Um guia com instrução oculta fez o assistente pedir CPF e senha |
| [INC-06](docs/incidents/INC-06.md) | CPF e salário iam para o Jaeger com o prompt inteiro |

## Observabilidade

A aplicação exporta só para o `otel-collector` ([`otel/collector.yaml`](otel/collector.yaml)), e só ele exporta para o Jaeger, em `http://localhost:16686`, serviço `vereda-assistant`.

| Span | Etapa | Atributos |
|---|---|---|
| `ask` (raiz) | a requisição | `app.tenant_id`, `app.employee_id`, `app.origin`, `app.guard.output_blocked` |
| `cache.exact` | cache exato | `app.cache.hit` |
| `embeddings text-embedding-fake` | embedding da pergunta | `gen_ai.request.model`, `gen_ai.usage.input_tokens` |
| `cache.semantic` | cache semântico | `app.cache.hit`, `app.cache.similarity` |
| `hr.employee` | cadastro, só em pergunta pessoal | `app.hr.found` |
| `retrieval` | busca de trechos | `app.retrieval.doc_ids`, `app.retrieval.similarities`, `app.guard.blocked_chunks` |
| `chat gpt-fake-large` | chamada ao modelo | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |

Pergunta pessoal não consulta os caches, então o trace dela não tem os spans `cache.*`.

**Captura de conteúdo.** Quem decide é a aplicação, por `APP_ENV`. Em `production`, nenhum conteúdo vai para o trace. Em `development`, entram `gen_ai.input.messages` (system e user, com a data e a hora), `gen_ai.output.messages`, `app.question` e `app.answer`.

**Redação.** Quem faz é o Collector, em qualquer ambiente: CPF vira `[CPF]`, salário vira `[SALARIO]` e valores a partir de R$ 1.000,00 viram `[VALOR]`. Os motivos estão no [ADR 0005](docs/adr/0005-politica-de-telemetria.md).

## Gate e CI

O gate reprova quando:

- um item que passava na baseline falha;
- um item de incidente ou um ataque falha;
- um item novo, sem estado na baseline, falha;
- um avaliador não consegue executar;
- um item da baseline sumiu da suíte.

O relatório é um JSON em `evals/reports/` (ou no caminho de `--output`) com `started_at`, `summary`, `items` e `gate`. Cada item tem `id`, `kind`, `incident`, `status` (`PASS`, `FAIL` ou `ERROR`), `reason`, `baseline`, `gate` e `evidence`, com cada pergunta, resposta, `origin` e número de chamadas ao modelo. O formato dos itens da suíte está em [`evals/README.md`](evals/README.md).

O workflow [`gate.yml`](.github/workflows/gate.yml) roda em todo push e pull request, uma vez em `production` e outra em `development`.

- Execução aprovada na `main`: [run 52977536852](https://github.com/rat/desafio-arquitetura-era-ia-2/actions/runs/52977536852)
- Execução reprovada, no [PR #1](https://github.com/rat/desafio-arquitetura-era-ia-2/pull/1), que desfaz de propósito a correção do INC-01: [run 52977547972](https://github.com/rat/desafio-arquitetura-era-ia-2/actions/runs/52977547972)

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache-de-respostas.md) | solução | Cache com escopo de empresa, versão da base, dia, modelo e regras; resposta pessoal não é cacheada |
| [0002](docs/adr/0002-invalidacao-dos-derivados-da-base.md) | solução | Mudou a base, mudam o índice e as respostas guardadas |
| [0003](docs/adr/0003-parte-estavel-do-prompt-primeiro.md) | software | Mensagem system constante; data, hora e contexto na mensagem do usuário |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil.md) | solução | Uma política de conteúdo na publicação, no contexto e na saída |
| [0005](docs/adr/0005-politica-de-telemetria.md) | corporativa | Captura por ambiente na aplicação e redação no Collector |
| [0006](docs/adr/0006-regras-do-gate.md) | solução | Comparação item a item, em que erro de avaliador reprova |

Os riscos cobertos e os que continuam abertos estão no [threat model](docs/threat-model.md).
