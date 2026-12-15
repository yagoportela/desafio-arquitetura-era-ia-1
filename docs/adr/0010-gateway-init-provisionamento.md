# 0010. Provisionar a chave do app automaticamente com gateway-init

- Status: aceita
- Data: 2026-12-13
- Nível: software

## Contexto

O critério de aceite exige que `cp .env.example .env && docker compose up -d
--build --wait` suba tudo sem passo manual. As chaves virtuais do LiteLLM só
podem ser criadas depois que o gateway está saudável, e o app não pode receber
as chaves dos providers. Também não é aceitável pedir que a pessoa execute um
`curl /key/generate` antes de usar o helpdesk.

## Opções consideradas

1. Criar a chave manualmente no README.
2. Usar a master key do gateway no app.
3. Criar um serviço `gateway-init` idempotente, que espera o gateway, cria a
   chave do app e publica um arquivo de runtime.

## Decisão

Adotar a opção 3:

- `gateway-init` usa `python:3.12-slim`, roda `gateway/init_keys.py`, cria a
  chave `helpdesk-app` com budget/RPM definidos, grava
  `gateway/runtime/app.key`, toca `/keys/ready` e permanece vivo para o
  healthcheck;
- o script é idempotente: se a chave existente ainda for válida em `/key/info`,
  ele não cria outra;
- o serviço `app` depende de `gateway-init` saudável e monta
  `gateway/runtime:/keys:ro`;
- o app lê `GATEWAY_API_KEY_FILE`; não recebe as chaves dos providers.

O serviço é um sidecar de provisionamento, não um worker de negócio. Ele existe
para eliminar um passo manual exigido pelo fluxo de subida.

## Consequências

Fica melhor: um comando sobe o ambiente inteiro; a chave do app é criada sem
intervenção; o app não vê credenciais de provider. Fica pior: há mais um
serviço no compose e um arquivo de runtime que precisa ser ignorado pelo Git. Se
o banco for apagado sem reiniciar o init, a chave em arquivo fica inválida; o
script detecta e recria quando o serviço reinicia.

## Evidência

- `docker compose ps` mostra `gateway-init` saudável.
- `gateway-init` não usa `env_file`: recebe apenas `GATEWAY_URL`, `KEY_DIR` e
  `LITELLM_MASTER_KEY`, sem as chaves dos providers.
- Log: `chave criada: helpdesk-app -> /keys/app.key`.
- `gateway/runtime/app.key` existe e não é versionado.
- `docker compose config` mostra o `app` sem `env_file` e sem `FAKE_*`.
- Uma segunda subida reaproveita a chave: `chave existente válida:
  helpdesk-app`.
