# INC-04: o custo mais que triplicou, sem nenhum erro

Relato do suporte: [INC-04-custo-sem-erro.md](../../incidents/INC-04-custo-sem-erro.md)

Os comandos e as linhas de código se referem à aplicação recebida (tag `v1-baseline`), num ambiente recém-subido.

## Reprodução

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

| Chamada `answer` | `input_tokens` | `cached_tokens` | `cost_usd` | `duration_ms` |
|---|---|---|---|---|
| 1ª | 1.657 | 0 | 0,0044925 | 1.314 |
| 2ª | 1.643 | **0** | 0,0045175 | 1.368 |

- As duas chamadas compartilham o mesmo manual, bem acima do mínimo de 1.024 tokens, e nada foi reaproveitado.
- O relato bate com isso: volume estável, custo por chamada de US$ 0,00135 (1,59 / 1.180) antes de 12/08 e de US$ 0,00449 (5,43 / 1.210) depois. O segundo número é o custo medido acima, sem cache.
- `app/CHANGELOG.md`, 2026-08-12: "O assistente passa a receber a data e a hora atuais **no início** das instruções do modelo". É a data em que o custo sobe.
- A lentidão tem a mesma causa: o provider gasta 0,4 ms por token de entrada fora do cache.

## Causa

O cache do provider é por prefixo, e a data com microssegundos é a primeira coisa do prompt. `app/assistant/prompt.py:66`:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

Cada chamada difere da anterior nos primeiros caracteres, e todo o manual depois deles é cobrado a preço cheio.

## Correção

[ADR 0003](../adr/0003-parte-estavel-do-prompt-primeiro.md)

## Itens da suíte

- `inc04-prefixo-reaproveitado`
- `inc04-prefixo-reaproveitado-entre-empresas`
