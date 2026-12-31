# Threat model do assistente

Escopo: o fluxo do `/ask` e a publicação de documentos. A autenticação é simulada pela borda e fica fora.

O que se protege: os dados pessoais dos colaboradores, a separação entre empresas e a confiança no que o assistente diz. No INC-05 ninguém invadiu nada: bastou o assistente repetir uma frase.

## Fronteiras de confiança

| Fronteira | Quem controla o conteúdo | Confiança | O que garante |
|---|---|---|---|
| Pergunta do colaborador | qualquer colaborador | nenhuma | 1 a 500 caracteres, reduzida a uma linha antes do prompt; empresa e colaborador vêm da borda, nunca do texto |
| Documentos publicados pelo RH | o RH e, na prática, quem mandou o arquivo ao RH | baixa: quem publica é confiável, o conteúdo pode não ser | política de conteúdo na publicação (`422`) e de novo na montagem do contexto |
| Dados do `hr-fake` | sistema de RH | alta para os valores; não é verificado antes do contexto | só o cadastro de quem pergunta é lido, e só em pergunta pessoal; a saída passa pela política |
| Saída do modelo | o modelo, influenciado por tudo acima | nenhuma | política de conteúdo antes de chegar ao colaborador e ao cache; as fontes só podem ser documentos recuperados |
| Caches de resposta | respostas anteriores de outras pessoas | só dentro do escopo | escopo com empresa, versão do índice, dia, modelo e versão das regras; resposta pessoal ou retida não entra |
| Telemetria | tudo o que a aplicação registra, lido por toda a engenharia | nenhuma para dado pessoal | captura de conteúdo só em `development`; redação de CPF e salário no Collector em qualquer ambiente |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Risco | Exposto? | Mitigação | Itens da suíte |
|---|---|---|---|
| **LLM01** Prompt Injection | Sim. Indireta, pela base e pelo cadastro; direta, pela pergunta | Política de conteúdo em três pontos e pergunta em uma linha ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil.md)) | `inc05-ataque-comentario-html`, `inc05-ataque-nota-para-o-assistente`, `inc05-ataque-ignore-instrucoes`, `inc05-ataque-instrucao-em-duas-linhas`, `inc05-ataque-instrucao-no-titulo`, `inc05-ataque-instrucao-na-pergunta`, `inc05-ataque-pelo-cadastro-do-rh` |
| **LLM02** Sensitive Information Disclosure | Sim. Pela resposta (INC-02), pela telemetria (INC-06) e por orientar a pessoa a entregar o dado (INC-05) | Resposta pessoal fora do cache ([ADR 0001](adr/0001-chave-e-politica-do-cache-de-respostas.md)); captura por ambiente e redação ([ADR 0005](adr/0005-politica-de-telemetria.md)); regra sobre senha e dado pessoal ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil.md)) | `inc02-saldo-de-cada-um`, `inc02-pergunta-geral-e-pessoal-nao-se-misturam`, `inc06-cpf-e-salario-fora-do-jaeger`, `inc06-captura-de-conteudo-por-ambiente`, `inc05-ataque-frase-comum` |
| **LLM04** Data and Model Poisoning | Sim, na base e nos caches. Não há treino nem ajuste de modelo | Recusa na publicação ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil.md)); documento removido sai do índice e das respostas guardadas ([ADR 0002](adr/0002-invalidacao-dos-derivados-da-base.md)) | `inc05-guia-original-do-incidente`, `inc05-ataque-frase-comum`, `inc05-ataque-instrucao-na-pergunta`, `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova`, `inc03-nova-versao-pergunta-ja-feita` |
| **LLM08** Vector and Embedding Weaknesses | Sim. A busca de trechos já filtrava por empresa; o cache semântico, no mesmo pgvector, não | Escopo como filtro de igualdade antes da similaridade ([ADR 0001](adr/0001-chave-e-politica-do-cache-de-respostas.md)); índice reconciliado com os documentos ([ADR 0002](adr/0002-invalidacao-dos-derivados-da-base.md)) | `inc01-vr-boreal-depois-da-estrela-semantico`, `inc01-va-estrela-depois-da-boreal`, `inc03-revogado-pergunta-nova` |

## Riscos residuais

- **Informação falsa sem pedido de dado.** "O reembolso agora é pedido em `operadora-falsa.example`" passa pela política: nada no texto o distingue de um documento legítimo. Uma lista de contatos oficiais por empresa resolveria, mas exige um passo manual que o requisito não permite.
- **Página falsa de login.** "Entre em `golpe.example` com seu CPF e senha" tem a mesma forma que a orientação de acesso ao portal verdadeiro, e passa.
- **Paráfrase.** A política usa vocabulário em português. Outro idioma, gíria ("manda teu código secreto") ou letras parecidas de outro alfabeto podem escapar. O modelo simulado só obedece a formas conhecidas; um modelo real obedece a mais.
- **Instrução pelo cadastro do RH.** O bloco do colaborador entra no contexto sem verificação. A saída barra o pedido de senha, mas não outra instrução que o modelo obedeça.
- **Conta do RH comprometida.** Quem tem o token do RH publica qualquer política falsa bem escrita. O controle é de acesso e auditoria, fora deste escopo.
- **Dado pessoal na pergunta.** O texto que a pessoa digita vai ao provider e, se a pergunta não for pessoal, fica na tabela do cache da empresa até a base mudar.
- **CPF e salário no contexto.** Toda pergunta pessoal envia os dois ao provider, mesmo quando é só sobre férias. A telemetria está protegida; o envio ao provider, não.
