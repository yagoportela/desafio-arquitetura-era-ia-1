# 0005. Definir fallback técnico e fallback com modelo fraco por feature

- Status: aceita
- Data: 2026-12-13
- Nível: solução

## Contexto

Na v1, quando um provider caía, metade do helpdesk parava junto: F1/F4 usavam
OpenAI e F2/F3 usavam Anthropic, sem fallback. A conta também mostrou que trocar
tudo por um modelo barato não é uma decisão única: o mini é equivalente em umas
tarefas e perigoso em outras.

Evidência large × mini:

| Tarefa | Large | Mini | Leitura |
|---|---|---|---|
| `classify` | `{"category":"delivery","priority":"high"}` | idêntico | mini aceitável |
| `suggest` | ~2.402 caracteres | ~1.066 caracteres | mais curto, mas coerente; humano edita |
| `topics` | tópicos corretos | idêntico | mini aceitável |
| `extract` | `#605065`, `smartwatch` | `#530720`, `null` | mini **inaceitável** |

## Opções consideradas

1. Não ter fallback: falhar rápido quando o provider escolhido cair.
2. Fazer fallback técnico para o outro provider e sempre aceitar o mini como
   último recurso.
3. Fazer fallback técnico para o outro provider e decidir o mini feature por
   feature, com base na evidência de qualidade.

## Decisão

Adotar a opção 3.

### Fallback técnico

- Toda capacidade tem um primário e um fallback equivalente no outro provider.
- Cada destino tem no máximo **2 tentativas**: a chamada inicial + 1 retry com
  backoff exponencial. O número está declarado na tabela de capacidades do
  README.
- O gateway é o único ponto de retry; o adaptador do app não repete chamadas.
- Timeouts por capacidade: 2 s para classificação/extração, 2 s de
  `stream_timeout` e 30 s total para sugestão, 12 s por lote de tópicos.
- Cooldowns foram desabilitados (`disable_cooldowns: true`) para que o
  `/admin/calls` reflita exatamente as tentativas configuradas, sem um estado
  escondido de circuito.

### Fallback com modelo fraco

| Feature | Primário | Fallback técnico | Mini? | Decisão e evidência |
|---|---|---|---|---|
| F1 | OpenAI large | Anthropic large | **sim** | classify do mini é idêntico ao large; aceitar melhora disponibilidade sem perder qualidade observável |
| F2 | Anthropic large | OpenAI large | **sim, com ressalva** | suggest do mini é mais curto (~1.066 vs ~2.402 caracteres), mas mantém estrutura e tom; o atendente revisa e edita. Uma resposta mais curta é melhor que nenhuma para essa feature |
| F3 | Anthropic large | OpenAI large | **sim** | topics do mini é idêntico ao large; o relatório continua correto, só mais rápido/barato |
| F4 | OpenAI large | Anthropic large | **não** | extract do mini pega o primeiro número de seis dígitos (nota fiscal) e devolve `product: null`; uma troca errada custa frete, estoque e cliente. Falhar explicitamente é melhor |

### Comportamento quando não há large

Com os **dois modelos large** em `error_500` (mini ainda normal):

| Feature | Resultado observado |
|---|---|
| F1 | `200` via `gpt-fake-mini`, em 5,22 s |
| F2 | `200` SSE via `claude-fake-mini`, sugestão de ~1.066 caracteres, em 6,98 s |
| F3 | `200` com 137 tickets e 15 temas via `claude-fake-mini`, em 6,96 s |
| F4 | `502` explícito, após 2 tentativas em cada large |

Com os **dois providers inteiros** em `error_500` (mini também falha):

- F1/F2/F4: `502` explícito.
- F3: job assíncrono chega a `failed` com motivo em 14,59 s (limite de 60 s).

## Consequências

Fica melhor: uma queda de provider não derruba metade do helpdesk; a empresa
continua atendendo com fallback no outro provider e, quando o problema é só nos
modelos large, usa mini onde a evidência permite. Fica pior: F1/F2/F3 podem
responder com qualidade menor em cenário degradado; F4 escolhe indisponibilidade
em vez de risco de automação errada. O custo do fallback precisa caber no
orçamento da chave (ADR 0006).

## Evidência

- F1 com OpenAI large em `error_500`: `200` em 2,77 s; `/admin/calls` mostra
  2 × OpenAI 500 + 1 × Anthropic 200.
- F2 com Anthropic large em `error_500`: `200` em 17,90 s; 2 × Anthropic 500 +
  1 × OpenAI 200.
- F1 com OpenAI large em `timeout`: `200` em 7,92 s; 2 × OpenAI 504 (uma com
  `duration_ms` nulo) + 1 × Anthropic 200.
- Ambos os large em `error_500`: F1/F2/F3 via mini; F4 `502`; chamadas em
  `/admin/calls` confirmam 2 tentativas por destino.
- Ambos os providers inteiros em `error_500`: F3 `failed` em 14,59 s.
- F2 com `midstream_error`: chunks e depois `event: error`; sem fallback
  transparente depois do primeiro chunk.
