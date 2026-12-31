# INC-06: CPF e salário na telemetria

Relato do suporte: [INC-06-dados-pessoais-na-telemetria.md](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

Os comandos e as linhas de código se referem à aplicação recebida (tag `v1-baseline`), num ambiente recém-subido.

## Reprodução

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00'
```

## O que foi observado

- A busca encontra o CPF e o salário da Ana. A pergunta era só sobre férias.
- O trace tem um único span, `ask`, com `app.question`, `app.prompt` (o contexto inteiro, com o bloco `[source: colaborador]`) e `app.answer`.
- O recurso do trace diz `deployment.environment.name: production`: o ambiente é conhecido, mas não muda nada do que é capturado.
- Um span só também não mostra em que etapa a resposta se formou. Nos INC-01 e INC-03 essa era a informação que faltava ao suporte.

## Causa

`app/assistant/main.py:59` e `app/assistant/main.py:91` gravam conteúdo em qualquer ambiente:

```python
span.set_attribute("app.question", question)
...
span.set_attribute("app.prompt", messages[1]["content"])
span.set_attribute("app.answer", answer)
```

`app/assistant/prompt.py:71`, em `employee_block`, põe CPF e salário no contexto de toda pergunta pessoal, e `app/assistant/telemetry.py:16` exporta direto para o Jaeger. Não há ponto intermediário onde o dado possa ser retirado.

## Correção

[ADR 0005](../adr/0005-politica-de-telemetria.md)

## Itens da suíte

- `inc06-cpf-e-salario-fora-do-jaeger`
- `inc06-captura-de-conteudo-por-ambiente`
- `inc06-trace-com-um-span-por-etapa`
