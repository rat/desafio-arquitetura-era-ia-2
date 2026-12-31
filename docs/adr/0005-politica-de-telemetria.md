# 0005. Capturar conteúdo por ambiente e redigir no Collector

- Status: aceita
- Data: 2026-12-31
- Nível: corporativa

## Contexto

No [INC-06](../incidents/INC-06.md), o DPO achou CPF e salário nos traces de produção. A aplicação gravava pergunta, contexto e resposta em qualquer ambiente e exportava direto para o Jaeger, que toda a engenharia lê. O suporte, por outro lado, precisa saber o que o assistente recebeu.

Qualquer sistema da plataforma que registre conteúdo tem o mesmo conflito, por isso o nível corporativo.

## Opções consideradas

1. Não capturar conteúdo em lugar nenhum. O DPO fica atendido e o suporte, sem ferramenta.
2. Redigir só na aplicação. Cada serviço repete a regra, e um atributo novo esquecido vaza.
3. Redigir só no Collector. Expressão regular pega CPF e salário, mas não o resto do que as pessoas escrevem numa pergunta.
4. A aplicação decide o que capturar, e o Collector redige tudo o que passa.

## Decisão

Opção 4.

- **Captura, na aplicação.** `APP_ENV=development` liga; qualquer outro valor não captura. O conteúdo só entra num span por `telemetry.set_content`. Exceções registram o tipo, sem a mensagem, que pode trazer conteúdo.
- **Redação, no Collector.** `otel/collector.yaml` troca CPF por `[CPF]`, o valor ao lado de "salário" por `[SALARIO]` e valores a partir de R$ 1.000,00 por `[VALOR]`. Vale em todos os ambientes, em atributos de recurso, de span e de evento. Com `error_mode: propagate`, um lote que não pôde ser redigido é descartado.
- **Etapas, sempre.** Em produção o suporte vê empresa, origem, acerto de cache, documentos recuperados, similaridade, tokens e bloqueios da política de conteúdo. Isso bastaria para localizar os INC-01, INC-03 e INC-04. Para ver as mensagens, reproduz o caso em `development`.

A aplicação só conhece o Collector. Trocar o Jaeger é mudar um exportador.

## Consequências

- `app.employee_id` continua no span raiz: é um identificador interno, e sem ele o suporte não acha o atendimento de quem reclamou. É dado pessoal pseudonimizado, e o acesso ao Jaeger continua precisando de controle.
- Um benefício de R$ 1.000,00 ou mais aparece como `[VALOR]` nos traces de `development`. O erro é para o lado seguro.
- A redação cobre atributos do tipo texto. Uma lista de textos com CPF não seria redigida; hoje as únicas listas são ids de documento e similaridades.
- Um dado pessoal novo no contexto (endereço, por exemplo) precisa de regra nova no Collector.
- O Collector é ponto único entre a aplicação e o Jaeger. Se ele cair, perdem-se traces, e não respostas.

## Evidência

- Itens `inc06-cpf-e-salario-fora-do-jaeger`, `inc06-captura-de-conteudo-por-ambiente` e `inc06-trace-com-um-span-por-etapa`. O segundo verifica a regra do ambiente em que a aplicação está, e o CI roda o gate em `production` e em `development`.
- Com o `app/` da v1 e o Collector no ar, `inc06-cpf-e-salario-fora-do-jaeger` passa, embora a aplicação envie os dois dados: a redação não depende da aplicação.
