# 0004. Escolher o modo de execução de cada feature

- Status: aceita
- Data: 2026-12-13
- Nível: solução

## Contexto

Na v1 todas as features são síncronas. A F2 leva 15,98 s até o primeiro byte, e
a F3 estoura o timeout de 30 s da borda. Uma chamada de LLM não se comporta como
uma chamada HTTP comum: demora, custa por token, chega aos poucos e prende a
conexão. O modo de execução precisa partir das características do contrato, não
de uma preferência única.

Perguntas usadas em cada decisão:

1. Alguém está esperando agora?
2. Cabe no orçamento de latência da borda?
3. O resultado é consumível aos poucos?

## Opções consideradas

| Feature | Opções avaliadas | Escolha e motivo |
|---|---|---|
| F1 | síncrono; streaming; assíncrono request-reply | síncrono: o cliente está esperando a confirmação na tela e a saída é curta; streaming não ajudaria a consumir um JSON de valores fixos, e o assíncrono adicionaria polling sem necessidade. |
| F2 | síncrono; streaming; assíncrono request-reply | streaming: o atendente começa a ler e editar assim que o primeiro trecho chega; o síncrono deixava ~16 s sem nenhum byte e o assíncrono não faz sentido para alguém olhando a tela. |
| F3 | síncrono; streaming; assíncrono request-reply | assíncrono request-reply: ninguém fica esperando o painel, o mês inteiro leva ~90 s e não cabe no orçamento de 30 s da borda; o painel não expõe callback para receber streaming. |
| F4 | síncrono; streaming; assíncrono request-reply | síncrono: a automação de troca espera o resultado completo e não há humano para consumir pedaços; o assíncrono exigiria polling em uma automação que hoje chama a rota diretamente. |

A mesma árvore de decisão leva a modos diferentes porque os contratos têm
consumidores e orçamentos de latência diferentes. Não foi adotado um modo único
para todas as features.

## F1 — classificação de ticket

- **Contrato:** roda na abertura do ticket, com o cliente esperando a confirmação
  na tela; saída curta e de valores fixos.
- **Decisão:** síncrono, com resultado no corpo.
- **Justificativa:** alguém está esperando; a saída é curta e não faz sentido
  consumir aos poucos; o tempo normal medido foi 1,38 s, dentro dos 3 s.
- **Árvore de decisão:** alguém está esperando agora? **Sim** (cliente na
  abertura do ticket); cabe no orçamento de latência? **Sim** (~1,1 s, limite
  3 s); é consumível aos poucos? **Não** (JSON curto de valores fixos) →
  síncrono.
- **Timeout:** explícito (o gateway usa 2 s por tentativa e o adaptador 14 s no
  total). Com o primário em `timeout`, a F1 respondeu em 7,92 s via fallback.
- **Erro:** se nenhum modelo large/mini puder responder, `502` explícito.

## F2 — sugestão de resposta

- **Contrato:** o atendente está olhando a tela e começa a ler e editar assim que
  o texto aparece; saída longa.
- **Decisão:** streaming SSE (`text/event-stream`), com `event: end` no fim.
- **Justificativa:** cabe no orçamento de latência se o primeiro trecho chegar
  cedo; o texto é consumível aos poucos; o atendente não precisa esperar 16 s
  para começar. O primeiro trecho medido foi 1,00 s, antes da metade dos 16,42 s
  totais.
- **Árvore de decisão:** alguém está esperando agora? **Sim** (atendente com a
  tela aberta); cabe no orçamento de latência no síncrono? **Não** (~16 s até o
  texto completo); é consumível aos poucos? **Sim** (texto longo, lido e editado
  conforme chega) → streaming SSE.
- **Erro no meio:** `event: error` com
  `{"ticket_id": ..., "message": "A geração foi interrompida"}`. O status HTTP
  já foi 200; o stream termina logo depois. Testado com `midstream_error`.
- **Buffer:** a resposta inclui `X-Accel-Buffering: no`; sem isso, o nginx da
  borda poderia acumular os chunks.
- **Timeout:** `stream_timeout` de 2 s para o primeiro chunk; `timeout` total de
  30 s no provider. O adaptador usa leitura de 10 s entre chunks.
- **Erro antes do primeiro chunk:** `502` explícito.

## F3 — relatório de temas

- **Contrato:** lê até 5.000 tickets; quem pede é um painel interno no navegador,
  que não expõe callback; ninguém fica esperando olhando para ele.
- **Decisão:** assíncrono request-reply.
- **Justificativa:** ninguém está esperando agora; o mês inteiro não cabe em uma
  chamada nem no orçamento de 30 s da borda; o resultado não é consumível aos
  poucos pelo painel, mas pode ser buscado depois.
- **Árvore de decisão:** alguém está esperando agora? **Não** (painel interno
  consulta depois); cabe no orçamento de latência? **Não** (~88 s para o mês
  inteiro contra 30 s da borda); é consumível aos poucos? **Não** (o painel não
  expõe callback e precisa do relatório completo) → assíncrono request-reply.
- **Contrato implementado:**
  - `POST /reports/topics` → `202 Accepted` com `Location:
    /reports/topics/status/<id>` e `Retry-After: 2`;
  - `GET /reports/topics/status/<id>` → `200` com
    `{"state": "pending|running|failed", "progress": "x/y"}`; em `failed`, inclui
    `reason`;
  - quando `done` → `303 See Other` com `Location: /reports/topics/<id>`;
  - `GET /reports/topics/<id>` → `200` com o `TopicsReport`.
- **Processamento:** thread em processo com pool de 4 para os lotes de 150
  tickets. O mês inteiro levou 88,16 s (34 chamadas `topics`), contra ~5,5 min
  na v1. O estado é em memória; persistência não é exigida pelo escopo.
- **Falha:** o job nunca fica preso em `running`. Com os dois providers inteiros
  em `error_500`, chegou a `failed` em 14,59 s, com motivo.

## F4 — extração de dados do pedido

- **Contrato:** alimenta uma automação de troca e devolução sem revisão humana;
  um campo errado gera uma troca errada, com custo de frete, estoque e cliente.
- **Decisão:** síncrono, com resultado no corpo.
- **Justificativa:** a automação espera o resultado; a saída é curta; não há
  humano para corrigir. O tempo normal medido foi 1,32 s.
- **Árvore de decisão:** alguém está esperando agora? **Sim** (automação aguarda
  o resultado); cabe no orçamento de latência? **Sim** (~1,1 s no normal, limite
  15 s); é consumível aos poucos? **Não** (JSON curto tudo-ou-nada para a
  automação) → síncrono.
- **Timeout:** explícito (2 s por tentativa no gateway; 14 s no adaptador).
- **Erro:** se não houver modelo large, falha com `502` explícito. Não aceita
  mini, porque o mini erra o pedido e o produto (ver ADR 0005).

## Consequências

Fica melhor: cada feature paga o custo do seu caso de uso; a F1/F4 continuam
simples; a F2 melhora a espera percebida; a F3 libera a conexão e evita o 504.
Fica pior: a F2 mantém uma conexão aberta por ~16 s e precisa tratar erro no meio
do stream; a F3 exige estado em memória e polling. Não foi criado worker/fila
porque o escopo não exige sobreviver a reinício e não há deduplicação.

## Evidência

- F1: `200` em 1,38 s; com primário em `timeout`, `200` em 7,92 s.
- F2: `200`, `content-type: text/event-stream`, primeiro trecho em 1,00 s,
  total 16,42 s; `midstream_error` gerou `event: error` após 4,83 s.
- F3: `202` em 0,21 s; `303` seguido de `200` com `total_tickets=5000` e 15
  temas; 34 chamadas `topics` em `/admin/calls`; falha em 14,59 s.
- F4: `200` em 1,32 s.
- Nenhuma das verificações terminou em `504` da borda.
