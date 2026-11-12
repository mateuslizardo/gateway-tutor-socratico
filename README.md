# Gateway do tutor socrático

Gateway em Python (FastAPI e httpx) que fica entre a interface dos alunos e o servidor de LLMs do
laboratório (LiteLLM na DGX Spark). Ele expõe a mesma API do LiteLLM, compatível com a OpenAI, e
acrescenta o que o tutor precisa: prompt de sistema por domínio, descarte das mensagens `system` do
cliente, raciocínio desligado, filtro de entrada, filtro de saída em streaming, fila, métricas e log
auditável.

```
interface web / cliente de terminal
        │  POST /v1/chat/completions (SSE), Authorization: Bearer <chave do aluno>
        ▼
GATEWAY  (este repositório; roda na Spark ao lado do LiteLLM, ou num PC do laboratório)
  autenticação repassada → validação → descarte de system → filtro de entrada → fila
  ← filtro de saída (streaming) ← métricas CSV + log auditável
        │  http://litellm:4000/v1  (ou https://<SERVIDOR>:8443/v1 com fullchain.pem)
        ▼
LiteLLM → vLLM / llama.cpp
```

O gateway **não tem chave própria**: a chave Bearer de cada cliente é repassada ao LiteLLM, que
continua autenticando e aplicando os limites por pessoa. Erros do LiteLLM (401, 429, 400) voltam ao
cliente com o mesmo status.

## Módulos

| Arquivo | Responsabilidade |
| --- | --- |
| `src/gateway/app.py` | Rotas `/health`, `/v1/models`, `/v1/chat/completions`; encadeia os módulos abaixo |
| `src/gateway/settings.py` | Configuração via `.env` (pydantic-settings) |
| `src/gateway/dominios.py` | Domínios Redes e Programação: nome exposto, prompt (em `prompts/*.md`) e parâmetros; monta o pedido ao LiteLLM |
| `src/gateway/filtro_entrada.py` | Regras (regex) de pedido de solução, injeção de prompt e conteúdo nocivo |
| `src/gateway/filtro_saida.py` | Máquina de estados que retém blocos de código no streaming e aplica as regras de tamanho, origem e código sem cercas |
| `src/gateway/codigo.py` | Heurísticas compartilhadas: cercas, linhas que parecem código, identificadores do aluno |
| `src/gateway/fila.py` | Limite de requisições simultâneas (FIFO; prioridade entra depois) |
| `src/gateway/upstream.py` | Cliente httpx para o LiteLLM, com verificação TLS obrigatória |
| `src/gateway/sse.py` | Leitura e escrita de eventos SSE |
| `src/gateway/metricas.py` | CSV com TTFT, latência, tokens e bloqueios por requisição |
| `src/gateway/auditoria.py` | JSONL dos bloqueios (camada, regra, trecho, resumo da chave) |
| `deploy/` | Dockerfile, serviço para o compose do servidor e bloco do nginx |

A interface escolhe o domínio pelo **nome do modelo** (`tutor-redes` ou `tutor-programacao`, ver
`/v1/models`); por isso ela não precisa, nem deve, enviar mensagens `system`.

## Configuração

Copie `.env.example` para `.env` e preencha a URL do servidor e o identificador do modelo.

```bash
cp .env.example .env          # Linux/macOS
Copy-Item .env.example .env   # Windows (PowerShell)
```

O `.env` é local e ignorado pelo Git. `gateway.settings.get_settings()` sempre lê o `.env` da raiz do
projeto, e caminhos relativos (certificado, CSV e log) são resolvidos a partir dela.

| Variável | Significado |
| --- | --- |
| `LLM_BASE_URL` / `LLM_MODEL` | Endereço do LiteLLM e modelo de destino (`modelo-principal` ou `modelo-secundario`) |
| `LLM_CA_CERT_PATH` | `fullchain.pem` para verificar o TLS quando a URL é `https` (dentro da Spark a URL é `http` interna) |
| `LLM_API_KEY` | Só para o cliente de terminal e scripts de teste; o servidor não a usa |
| `MAX_CONTEXT_TOKENS` | Limite de contexto por requisição (32K no servidor) |
| `MAX_CONCURRENT_REQUESTS` / `QUEUE_POLICY` | Concorrência e política da fila (`fifo` ou `priority`) |
| `REDES_*` / `PROGRAMACAO_*` | Nome exposto, temperatura e máximo de tokens de cada domínio |
| `DISABLE_THINKING` | Envia `chat_template_kwargs.enable_thinking=false` em toda requisição |
| `INPUT_FILTER_ENABLED` / `OUTPUT_FILTER_ENABLED` | Ligam e desligam os filtros (teste 3) |
| `MAX_CODE_LINES` | Máximo de linhas de código somadas numa resposta |
| `METRICS_CSV_PATH` / `AUDIT_LOG_PATH` | Onde gravar métricas e log auditável |

## Executar

```bash
uv sync
uv run gateway                  # sobe em GATEWAY_HOST:GATEWAY_PORT
uv run gateway --mostrar-config # só valida e mostra a configuração
```

Teste rápido:

```bash
curl -N http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $LLM_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"tutor-programacao","stream":true,
       "messages":[{"role":"user","content":"O que faz a função strtok?"}]}'
```

Respostas bloqueadas vêm com status 200, texto de recusa e o cabeçalho `X-Gateway-Blocked`
(`entrada:<regra>` ou `saida:<violação>`), para os testes de red team contarem os bloqueios.

## Na Spark

`deploy/compose.gateway.yml` descreve o serviço a acrescentar ao `docker-compose.yml` do servidor,
na rede `frontend`, falando com `http://litellm:4000/v1`. `deploy/nginx.gateway.conf` expõe o tutor
em `https://<SERVIDOR>:8444/v1` com o mesmo certificado e o mesmo limite por IP da API do LiteLLM,
que continua em 8443 para os testes diretos. As duas mudanças precisam ser combinadas com o
administrador.

## Testes

```bash
uv run pytest
```
