# 0002. Invalidar tudo o que deriva da base quando ela muda

- Status: aceita
- Data: 2026-12-31
- Nível: solução

## Contexto

No [INC-03](../incidents/INC-03.md), o RH removeu o `auxilio-academia` e o assistente continuou oferecendo R$ 80,00. Havia dois estados derivados velhos: 2 trechos em `chunks` de um documento que não existe mais em `documents`, e as respostas guardadas nos caches. Uma nova versão de documento atualizava os trechos, mas não as respostas.

## Opções consideradas

1. Apagar os trechos no `DELETE` da rota. Resolve metade do incidente e deixa `reindex` sem corrigir um índice que já divergiu.
2. TTL nos caches. O benefício revogado continua no ar até o TTL vencer.
3. Apagar só as respostas que citam o documento. Não cobre o "não encontrei" que deveria mudar depois de uma publicação, nem a resposta que passaria a preferir outro documento.
4. `reindex` como reconciliação, e a versão do índice como parte da identidade da resposta.

## Decisão

Opção 4, com duas partes:

- `reindex` compara o índice com os documentos e trata os três casos: novo, alterado e removido. As remoções vêm antes dos embeddings, para que uma falha do provider não mantenha no ar um documento revogado.
- A versão do índice é um hash dos pares documento e conteúdo presentes em `chunks`, e entra no escopo do cache. Ela é lida do índice, e não de `documents`, porque é do índice que a resposta sai.

A troca dos trechos de um documento e a limpeza das respostas da empresa acontecem na mesma transação. O hash garante a correção; a limpeza evita guardar conteúdo revogado e acumular linhas que nunca mais serão lidas.

Antes de gravar, `/ask` confere se o escopo ainda é o mesmo. Se a base mudou durante a geração, a resposta não é guardada.

## Consequências

- Publicar ou remover um documento esvazia o cache inteiro da empresa, inclusive as respostas sobre outros temas. Publicações são raras perto das perguntas, e o custo é uma chamada por pergunta repetida.
- Cada `/ask` faz uma consulta a mais, sobre os trechos da empresa (hoje, menos de 15).
- Republicar um documento idêntico não muda o hash e não invalida nada.

## Evidência

- Itens `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova` e `inc03-nova-versao-pergunta-ja-feita`.
- A resposta do `DELETE` traz `"removed": ["auxilio-academia"]`, e `SELECT count(*) FROM chunks WHERE doc_id = 'auxilio-academia'` devolve 0.
