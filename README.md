# Gateway

## Configuração

Copie `.env.example` para `.env` e preencha a URL, a chave de API e o identificador do modelo fornecidos pelo administrador.

Linux/macOS:

```bash
cp .env.example .env
```

Windows (PowerShell):

```powershell
Copy-Item .env.example .env
```

O arquivo `.env` é local e ignorado pelo Git. As configurações são carregadas por `gateway.settings.get_settings()`, que sempre lê o `.env` da raiz do projeto, qualquer que seja a pasta de onde o gateway é executado. Caminhos relativos (certificado, CSV de métricas e log) também são resolvidos a partir da raiz.

Principais variáveis:

| Variável | Significado |
| --- | --- |
| `LLM_CA_CERT_PATH` | Caminho do `fullchain.pem` usado para verificar o TLS do servidor |
| `MAX_CONTEXT_TOKENS` | Limite de contexto por requisição (32K no servidor) |
| `MAX_CONCURRENT_REQUESTS` / `QUEUE_POLICY` | Concorrência e política da fila (`fifo` ou `priority`) |
| `REDES_*` / `PROGRAMACAO_*` | Temperatura e máximo de tokens de cada domínio |
| `MAX_CODE_LINES` | Máximo de linhas de código somadas numa resposta (filtro de saída) |
| `CACHE_SIMILARITY_THRESHOLD` | Limiar de similaridade do cache semântico |

Para conferir a configuração carregada:

```bash
uv run gateway
```

## Testes

```bash
uv run pytest
```
