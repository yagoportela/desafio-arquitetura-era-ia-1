# 0002. Posicionar o LiteLLM Proxy como gateway self-hosted

- Status: aceita
- Data: 2026-12-13
- Nível: solução

## Contexto

Na v1, cada feature importa o SDK do provider, conhece o nome físico do modelo e
carrega a credencial. A medição mostrou `llm` (D=0.80) e `config` (D=1.00) na
zona de dor. Além disso, não existe um ponto único para timeout, retry,
fallback, orçamento ou troca de modelo. O requisito 5 pede um AI Gateway
self-hosted rodando como serviço `gateway`.

## Opções consideradas

1. Continuar com SDK direto e espalhar resiliência por feature.
2. Escrever um gateway próprio em FastAPI.
3. Usar o LiteLLM Proxy self-hosted, com Postgres para chaves e orçamentos.

## Decisão

Usar o **LiteLLM Proxy** como serviço `gateway`, exposto em `gateway:4000`
dentro do compose. A aplicação fala apenas com o gateway, usando capacidades
lógicas e uma chave virtual. O gateway fala com OpenAI e Anthropic (simulados
pelo `provider-fake`) e concentra timeout, retry, backoff, fallback, preços,
orçamento e limite de requisições.

A posição é:

```text
edge -> app -> gateway -> provider-fake (OpenAI/Anthropic)
```

O `app` não tem rota para o provider; o `edge` continua sendo a única entrada
oficial do helpdesk.

## Consequências

Fica melhor: a aplicação deixa de depender de SDK, formato de API e credencial;
a troca de modelo passa a ser configuração; resiliência e governança ficam em um
lugar só. Fica pior: o gateway e o Postgres viram serviços a operar, e a
configuração do gateway passa a ser um artefato crítico. Uma falha do gateway
afeta todas as features; por isso ele tem healthcheck, retry e fallback
próprios.

## Evidência

- `compose.yaml` declara `gateway`, `gateway-db` e `gateway-init`; o `app`
  depende de `gateway-init` saudável.
- `GET localhost:4000/v1/models` com a chave do app lista apenas nomes lógicos
  (`helpdesk-*`).
- `GET localhost:4000/health/liveliness` responde `200`.
- A troca de `gpt-fake-large` por `gpt-fake-mini` no `gateway/config.yaml`
  apareceu em `/admin/calls` sem reiniciar o `app` (ver ADR 0003).
