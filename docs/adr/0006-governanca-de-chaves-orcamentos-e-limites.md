# 0006. Governar chaves, orçamentos e limites no gateway

- Status: aceita
- Data: 2026-12-13
- Nível: solução

## Contexto

Na v1 as chaves dos providers ficavam em `config.py` e chegavam ao serviço
`app` por `env_file`. Não havia orçamento, limite de requisições nem um lugar
único para acompanhar custo. O requisito 5 exige pelo menos uma chave com
orçamento e uma com limite de requisições, com a recusa acontecendo antes do
provider.

## Opções consideradas

1. Usar a master key do gateway em todo lugar, sem orçamento por aplicação.
2. Criar chaves virtuais estáticas em arquivo, sem banco.
3. Criar chaves virtuais no LiteLLM com Postgres, provisionamento automático e
   limites por chave.

## Decisão

Adotar a opção 3:

- o **Postgres** (`gateway-db`) guarda as chaves virtuais, o spend e os limites;
- o **gateway-init** cria automaticamente a chave `helpdesk-app` com
  `max_budget=50`, `budget_duration=30d` e `rpm_limit=300`, gravando a chave em
  `gateway/runtime/app.key`;
- o serviço `app` lê apenas esse arquivo de chave do gateway; não recebe as
  chaves dos providers;
- a chave do app tem acesso às capacidades primárias, fallbacks e mini
  necessários para a política do ADR 0005;
- o roteiro `gateway/governance_demo.py` cria chaves temporárias com orçamento
  mínimo e RPM 1 para demonstrar as recusas;
- recusas de governança acontecem no gateway, antes de qualquer chamada ao
  provider. O status observado foi `429` com tipo `budget_exceeded` para
  orçamento e `429` com tipo `throttling_error` para RPM.

Não foi usada a master key como chave da aplicação, porque ela ignora os limites
por chave e não permite demonstrar governança.

## Consequências

Fica melhor: credenciais de provider fora do app; custo e taxa por aplicação;
recusa antes de gastar token; criação de chave sem passo manual. Fica pior: mais
um banco para operar, migrações do LiteLLM no primeiro start, e a chave do app
precisa ser renovada se o banco for apagado (o `gateway-init` recria ao subir de
novo). O arquivo de runtime não é versionado.

## Evidência

`python gateway/governance_demo.py`:

```text
== governança: orçamento ==
  primeira chamada: 200
  chamada seguinte: 429 budget_exceeded
  chamadas no provider depois da recusa: 0
== governança: limite de requisições ==
  primeira chamada: 200
  chamada seguinte: 429 throttling_error
  chamadas no provider depois da recusa: 0
OK: orçamento e RPM recusaram antes do provider.
```

- `docker compose exec app env` não contém `FAKE_OPENAI_KEY`,
  `FAKE_ANTHROPIC_KEY` nem as chaves `sk-*` dos providers. As variáveis
  adicionadas pela aplicação são `GATEWAY_BASE_URL`, `GATEWAY_API_KEY_FILE` e
  `TICKETS_FILE`; a imagem base ainda expõe variáveis próprias, como `PATH` e
  `LANG`.
- `docker compose config` mostra o serviço `app` sem `env_file` e sem
  `FAKE_*`.
- O `gateway-init` grava `gateway/runtime/app.key`; o arquivo é ignorado pelo
  Git.
