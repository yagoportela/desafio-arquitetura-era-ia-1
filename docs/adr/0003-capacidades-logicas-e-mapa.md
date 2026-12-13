# 0003. Usar capacidades lógicas e mapear para modelos no gateway

- Status: aceita
- Data: 2026-12-13
- Nível: solução

## Contexto

Os nomes `gpt-fake-large` e `claude-fake-large` estavam em `config.py`, dentro
da aplicação. Trocar um modelo exigia alterar código, rebuildar e recriar o
container do app. O negócio precisa trocar modelo e provider por configuração,
sem deploy da aplicação.

## Opções consideradas

1. Manter os nomes físicos em variáveis de ambiente do app.
2. Criar um mapa de nomes dentro do app.
3. Definir capacidades lógicas no gateway e mapear para os modelos físicos na
   configuração do gateway.

## Decisão

Adotar a opção 3. A aplicação conhece apenas quatro capacidades:

| Capacidade lógica | Feature | Primário | Fallback técnico | Modelo fraco |
|---|---|---|---|---|
| `helpdesk-classify` | F1 | OpenAI large | Anthropic large | OpenAI mini |
| `helpdesk-suggest` | F2 | Anthropic large | OpenAI large | Anthropic mini |
| `helpdesk-topics` | F3 | Anthropic large | OpenAI large | Anthropic mini |
| `helpdesk-extract` | F4 | OpenAI large | Anthropic large | não |

O mapa físico, os preços por token e os timeouts vivem em
`gateway/config.yaml`. O app envia `model: helpdesk-*`; nunca um nome
`gpt-fake-*` ou `claude-fake-*`.

## Consequências

Fica melhor: trocar o modelo de uma capacidade é editar uma linha do
`gateway/config.yaml` e reiniciar só o gateway. O app não é reconstruído nem
reiniciado. Fica pior: a configuração do gateway passa a ser o lugar onde se
enxerga o custo e o roteamento; qualquer erro de mapa afeta a capacidade
correspondente.

## Evidência

- `grep -rE "gpt-fake|claude-fake" app/` não retorna nada.
- `GET localhost:4000/v1/models` mostra `helpdesk-classify`,
  `helpdesk-suggest`, `helpdesk-topics` e `helpdesk-extract`.
- Troca de modelo: alterar `model: openai/gpt-fake-large` para
  `model: openai/gpt-fake-mini` na capacidade `helpdesk-classify`, executar
  `docker compose restart gateway` e chamar a F1. `/admin/calls` mostra
  `gpt-fake-mini`; o `StartedAt` do container `app` não muda.
