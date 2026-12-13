# 0009. Usar Postgres para persistir a governança do gateway

- Status: aceita
- Data: 2026-12-13
- Nível: software

## Contexto

O requisito 5 exige chaves virtuais com orçamento e limite de requisições. O
LiteLLM usa um banco para persistir chaves, spend, budgets e limites. Sem banco,
a aplicação teria que usar a master key e não haveria orçamento por chave nem
recusa demonstrável antes do provider.

## Opções consideradas

1. Não ter banco e usar a master key do gateway (sem governança real).
2. Usar um Postgres externo/SaaS.
3. Subir um serviço `gateway-db` com Postgres no compose, com volume local.

## Decisão

Adotar a opção 3: o serviço `gateway-db` usa `postgres:16-alpine`, com volume
`gateway-db-data`, healthcheck `pg_isready` e credenciais locais no `.env`. O
gateway aponta para `gateway-db:5432` via `DATABASE_URL`.

O serviço existe por causa do requisito 5; não é uma escolha de conveniência. A
alternativa sem banco não permite provar orçamento nem limite por chave, e a
alternativa SaaS viola a restrição de subir tudo localmente.

## Consequências

Fica melhor: governança real, spend por chave, persistência das chaves e
recusas antes do provider. Fica pior: mais um serviço para operar, migrações do
LiteLLM no primeiro start e um volume que precisa ser preservado (ou recriado
junto com as chaves). `docker compose down -v` apaga a governança; o
`gateway-init` recria a chave do app no próximo start.

## Evidência

- `compose.yaml` declara `gateway-db` e o volume `gateway-db-data`.
- `docker compose ps` mostra `gateway-db` saudável.
- `python gateway/governance_demo.py` cria chaves, demonstra orçamento/RPM e
  mostra `0` chamadas no provider depois da recusa.
- As chaves criadas persistem no volume e a chave do app é reaproveitada quando
  ainda é válida.
