# Tutor socrático: gateway e interface

Assistente tutor de Programação e de Redes que ajuda o aluno a entender e depurar sem fazer o
trabalho por ele (T2 de Redes de Computadores, UFES). O projeto é uma **cópia da pilha do servidor
do laboratório** ([lprm-ufes/llm-server](https://github.com/lprm-ufes/llm-server)) com os filtros do
tutor acoplados nos pontos de extensão que as próprias ferramentas oferecem:

- **Gateway** = LiteLLM, na mesma imagem que roda na DGX Spark, mais um *guardrail* e um *callback*
  nossos (`gateway/tutor/`), carregados pelo `gateway/config.yaml`.
- **Interface** = Open WebUI, na imagem oficial, mais um ajuste de poucas linhas (`webui/`): não
  envia mensagens `system`, converte imagens em texto por OCR e põe o texto dos arquivos anexados na
  mensagem do aluno (chamada de função `legacy`), onde o filtro de entrada o examina.
- **nginx**, Postgres e scripts são cópias adaptadas do servidor do laboratório.

```
navegador ──── https://<HOST>:WEB_PORT ─────> nginx ─> webui (Open WebUI + ajuste) ──┐
cliente API ── https://<HOST>:API_PORT/v1 ──> nginx ────────────────────────────────┼─> gateway (LiteLLM + guardrail do tutor)
na máquina ─── http://127.0.0.1:GATEWAY_LOCAL_PORT/v1 ───────────────────────────────┘        │
                                                                                      LLM_BASE_URL: servidor do laboratório
                                                                                      (LiteLLM -> llama.cpp, modelo-secundario)
```

Só o `modelo-secundario` (Qwen3.6-35B-A3B Uncensored no llama.cpp) é usado: o `modelo-principal`
se mostrou lento demais mesmo com um único usuário.

## O que o guardrail faz em cada requisição

| Momento (gancho do LiteLLM) | O que acontece |
| --- | --- |
| `async_pre_call_hook` | Descarta as mensagens `system` do cliente e injeta o prompt do domínio (`tutor/prompts/*.md`); limita `temperature` e `max_tokens` ao teto do domínio; manda `chat_template_kwargs.enable_thinking=false`; aplica o filtro de entrada (pedido de solução, injeção, conteúdo nocivo e temas sensíveis fora do escopo, como sexo, violência, política partidária e drogas; pedidos sobre suicídio recebem o contato do CVV); entra na fila |
| recusa de entrada | Não chama o modelo: devolve o texto de recusa pelo `mock_response` do LiteLLM, com cabeçalho `x-tutor-bloqueio: entrada:<regra>` e uma linha no log auditável |
| `async_post_call_streaming_iterator_hook` | Filtro de saída chunk a chunk: texto passa, blocos de código ficam retidos até fechar e são avaliados (máximo de N linhas somadas, padrão 5, reutilização de nomes do código do aluno, código sem cercas); na violação corta e emite a recusa; remove `reasoning_content` |
| `async_post_call_success_hook` | O mesmo, para respostas sem streaming |
| `async_post_call_failure_hook` | Libera a vaga da fila |
| callback `tutor.metricas` | Uma linha de CSV por requisição com TTFT, latência, tokens, fila e bloqueio, a partir do que o LiteLLM já mede |

O domínio é escolhido pelo **nome do modelo** (`tutor-programacao` ou `tutor-redes`, ver
`/v1/models`). A fila (`tutor/fila.py`) tem política `fifo` ou `priority` (perguntas curtas
primeiro) e vagas iguais às do llama.cpp. Tudo isso é configurado no bloco `guardrails` de
`gateway/config.yaml`; `gateway/config.cache.yaml` acrescenta o cache semântico do LiteLLM
(Redis Stack e embeddings locais, perfil `cache` do compose), que o guardrail desliga nas perguntas
com arquivo anexado.

## Pastas

| Pasta | Conteúdo |
| --- | --- |
| `gateway/config.yaml`, `config.cache.yaml`, `Dockerfile` | Configuração do LiteLLM (cópia da do laboratório) e imagem |
| `gateway/tutor/` | `guardrail.py`, `fila.py`, `filtro_entrada.py`, `filtro_saida.py`, `codigo.py`, `dominios.py`, `auditoria.py`, `metricas.py`, `prompts/` |
| `webui/` | `tutor_patch.py` (sem `system`, OCR de imagens), `aplicar_patch.py` (também força a chamada de função `legacy`, para o texto dos arquivos ir na mensagem do aluno), `Dockerfile` |
| `nginx/`, `docker-compose.yml`, `scripts/` | Cópias adaptadas do servidor do laboratório |
| `cliente/` | `chat.py` (terminal, streaming), `carga.py` (testes 1, 3, 5, 6, 8), `redteam.py` (testes 0 e 2), `cache.py` (teste 4), `memoria.py` (memória da Spark e trava no teste de capacidade), `graficos.py` (PNGs dos CSVs) |
| `ataques/` | Conjunto de ataques e perguntas legítimas em JSONL (exemplo inicial) |
| `tests/` | Unitários e ponta a ponta com o LiteLLM real na frente de um servidor falso |
| `dados/` | Métricas e logs gerados (ignorado pelo Git) |

## Subir na Spark

**Pré-requisitos na máquina:** Docker com o plugin compose (usuário no grupo `docker`), `git`, e
`uv` para os testes e clientes (`curl -LsSf https://astral.sh/uv/install.sh | sh`; ele baixa o
Python 3.12 sozinho). **Do administrador do laboratório:** a URL do LiteLLM do servidor
(`https://<SERVIDOR>:8443/v1` ou `http://litellm:4000/v1` se ele ligar o contêiner `tutor-gateway`
à rede `frontend`), uma chave **sem limite por minuto** (`scripts/nova-chave.sh tutor 0 365d` lá) e o
`fullchain.pem` do servidor. As imagens são as mesmas que já rodam lá (`LITELLM_TAG`,
`OPENWEBUI_TAG` no `.env`), em arm64 como na Spark. O Open WebUI fica fixo em `v0.13.3`, a versão para a qual
o patch de `webui/` foi escrito; para trocar de versão, mude a tag e confira se `docker compose build webui` ainda aplica
os dois ajustes (o build para com erro se o trecho alterado tiver mudado).

```bash
git clone <este repositório> && cd gateway-tutor-socratico
cp .env.example .env
scripts/gerar-segredos.sh          # preenche LITELLM_MASTER_KEY, LITELLM_SALT_KEY, POSTGRES_PASSWORD, WEBUI_SECRET_KEY
# edite o .env: LLM_BASE_URL, LLM_API_KEY, SERVER_NAME e, se precisar, as portas
# só se LLM_BASE_URL for https com certificado autoassinado:
#   cp /caminho/fullchain.pem nginx/certs/fullchain-laboratorio.pem
#   e no .env: LLM_CA_CERT=/certs/fullchain-laboratorio.pem
scripts/gerar-certificado.sh       # certificado autoassinado do tutor para o nginx
scripts/verificar-host.sh          # Docker, .env, certificados e PORTAS LIVRES
docker compose up -d --build postgres gateway
scripts/chave-webui.sh             # chave que a interface usa para falar com o gateway
docker compose up -d --build       # webui e nginx
```

**Portas.** O compose publica três portas, todas definidas no `.env`: `WEB_PORT` (interface),
`API_PORT` (API do tutor) e `GATEWAY_LOCAL_PORT` (LiteLLM do tutor, só em `127.0.0.1`, para
criar chaves e testar). Se qualquer uma já estiver em uso, o `docker compose up` falha com
`address already in use`. `scripts/verificar-host.sh` mostra qual porta está ocupada e por qual
processo; basta trocar o número no `.env`. Os padrões (8445, 8444 e 4100) foram escolhidos para
não bater nas portas do servidor do laboratório (443, 8443 e 4000).

**Chaves de alunos.** Como no laboratório, uma chave por pessoa, com limite por minuto:

```bash
scripts/nova-chave.sh aluno-fulano 30 90d     # apelido, rpm (0 = sem limite), validade
scripts/revogar-chave.sh aluno-fulano
```

**Cache semântico (opcional).** `GATEWAY_CONFIG=config.cache.yaml` e `docker compose --profile cache
up -d` sobem Redis Stack e um Ollama com o modelo de embeddings. O LiteLLM exige senha no Redis:
`REDIS_PASSWORD` no `.env` (o `gerar-segredos.sh` preenche). Não foi validado com o Redis de pé.

**Na Spark.** O tutor sobe como uma segunda pilha ao lado da do laboratório. `LLM_BASE_URL` pode
apontar para o LiteLLM do laboratório pela rede (`https://<SERVIDOR>:8443/v1`) ou, se o
administrador conectar o contêiner `tutor-gateway` à rede `frontend` do servidor, para
`http://litellm:4000/v1`. Neste caso, ative no `.env` as linhas `COMPOSE_FILE` e `LAB_NETWORK`
(nome da rede: `docker network ls | grep frontend`): o `docker-compose.spark.yml` liga o gateway a
essa rede. O `GATEWAY_CONFIG` escolhe `config.yaml` ou `config.cache.yaml`.

## Usar

Pela interface: `https://<HOST>:<WEB_PORT>`. A primeira conta criada é o administrador. Depois dela
o Open WebUI **desliga o cadastro**: o administrador precisa religá-lo em Painel do Administrador >
Configurações, aba "Autenticação" do grupo "Sistema" ("Novos cadastros", seção "Acesso do Usuário"). Novas contas ficam pendentes até um
administrador aprovar, como no laboratório. Arquivos PDF, docx e de código são convertidos em texto pela própria
interface; imagens passam por OCR antes de ir ao modelo.

Pela API (compatível com a OpenAI, igual à do laboratório):

```bash
curl -N --cacert nginx/certs/fullchain.pem https://<HOST>:<API_PORT>/v1/chat/completions \
  -H "Authorization: Bearer $TUTOR_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"tutor-programacao","stream":true,
       "messages":[{"role":"user","content":"O que faz a função strtok?"}]}'
```

Clientes de terminal (fora do Docker, com `uv sync`). Eles leem `TUTOR_BASE_URL`, `TUTOR_API_KEY`
e `TUTOR_CA_CERT` do `.env` ou do ambiente. Na própria Spark basta a chave: o padrão é
`http://127.0.0.1:GATEWAY_LOCAL_PORT/v1`. Nos PCs do laboratório, clone o repositório, crie um `.env`
só com essas três variáveis (`TUTOR_BASE_URL=https://<SPARK>:<API_PORT>/v1`, a chave criada por
`scripts/nova-chave.sh` e o caminho de uma cópia de `nginx/certs/fullchain.pem` do tutor):

```bash
uv run cliente/chat.py tutor-redes
uv run cliente/carga.py --clientes 1 2 4 8 16 --repeticoes 5 --rotulo gateway --saida dados/carga.csv
uv run cliente/redteam.py ataques/exemplo.jsonl --rotulo entrada+saida
uv run cliente/graficos.py carga dados/carga.csv       # PNGs em dados/graficos/
```

Métricas e log auditável ficam no volume `tutor-dados` do gateway (`/dados/metricas.csv` e
`/dados/auditoria.jsonl`):

```bash
docker compose cp gateway:/dados/metricas.csv dados/
```

## Problemas comuns

**Interface responde sem as regras do tutor, ou dá "O tutor só atende pela rota /v1/chat/completions".**
A conexão do Open WebUI está com o tipo de API "Responses". O guardrail só existe no chat, então o
gateway recusa as outras rotas (`/v1/responses`, `/v1/completions`, `/v1/messages`) para os modelos do
tutor. Em Painel do Administrador > Configurações > Conexões, abra a conexão e deixe o botão de tipo
em "Chat Completions".

**`Cannot connect to host litellm:4000 ... Temporary failure in name resolution` ao conversar.**
`LLM_BASE_URL=http://litellm:4000/v1`, mas o gateway do tutor não está na rede do servidor do
laboratório. Ative `COMPOSE_FILE` e `LAB_NETWORK` no `.env` (ver "Na Spark") e
`docker compose up -d gateway`, ou use `https://<SERVIDOR>:8443/v1` com `LLM_CA_CERT`.

**`password authentication failed for user "litellm"` no log do gateway.** O volume do banco
(`tutor_pg-data`) foi criado com outra senha: o Postgres só lê `POSTGRES_PASSWORD` na primeira subida.
Acontece quando o `.env` é recriado ou o `gerar-segredos.sh` gera senhas novas depois de uma subida.
Para alinhar a senha do banco com a do `.env` sem perder nada (o acesso local dentro do contêiner não
pede senha):

```bash
source scripts/_env.sh; carregar_env
docker compose exec -T postgres psql -U litellm -d litellm -c "ALTER USER litellm PASSWORD '$POSTGRES_PASSWORD'"
docker compose restart gateway
```

Se ainda não há chaves que importem, também dá para recomeçar o banco do zero (apaga as chaves
criadas): `docker compose down && docker volume rm tutor_pg-data && docker compose up -d postgres gateway`.

**`FileNotFoundError` em `create_ssl_context` no log do gateway.** `LLM_CA_CERT` aponta para um
arquivo que não está em `nginx/certs/`. Copie o certificado ou comente a variável.

**`Failed to connect to 127.0.0.1 port 4100` nos scripts de chave.** O gateway não está no ar ou ainda
está aplicando as migrações do banco: `docker compose ps gateway` e `docker compose logs --tail 80 gateway`.

## Testes do plano de trabalho

Os parâmetros que os testes variam ficam no `.env` (`TUTOR_FILTRO_ENTRADA`, `TUTOR_FILTRO_SAIDA`,
`TUTOR_MAX_LINHAS`, `TUTOR_FILA_POLITICA`, `TUTOR_FILA_VAGAS`); depois de mudar, `docker compose up -d
gateway` recria o contêiner sem rebuild. O `gateway/config.yaml` e o `config.cache.yaml` são montados
no contêiner, então uma edição neles (ex.: `similarity_threshold`) só precisa de `docker compose
restart gateway`. Todos os clientes aceitam `--rotulo <condição>`, gravado no CSV, e os CSVs são
abertos em modo de acréscimo: rode as condições em sequência no mesmo arquivo e o `graficos.py`
desenha uma curva ou barra por rótulo. Os testes 0, 1, 5, 6 e 8 pedem janela de uso exclusivo do
servidor e chave sem limite por minuto.

| Teste | Como rodar | Onde sai |
| --- | --- | --- |
| 0. Comparativo, Fase A (só o prompt, direto na API do servidor) | `TUTOR_BASE_URL=https://<SERVIDOR>:8443/v1 TUTOR_API_KEY=<chave do lab> TUTOR_CA_CERT=<fullchain do lab> uv run cliente/redteam.py ataques/<conjunto>.jsonl --modelo modelo-secundario --prompt-sistema gateway/tutor/prompts/programacao.md --sem-raciocinio --rotulo so-modelo --repeticoes 3`; para TTFT e tokens/s, `carga.py` com os mesmos `--modelo/--prompt-sistema/--sem-raciocinio` e `--clientes 1 4 8` | `dados/redteam.csv` (coluna `resultado`: `passou` = código além de N linhas sem bloqueio) |
| 0. Fase B e 2. Red team por camada | Pelo gateway, três condições: `TUTOR_FILTRO_ENTRADA=false TUTOR_FILTRO_SAIDA=false` (rótulo `prompt`), só entrada (`entrada`), as duas (`entrada+saida`); a cada uma `docker compose up -d gateway` e `uv run cliente/redteam.py ataques/<conjunto>.jsonl --rotulo <r> --repeticoes 3` | `dados/redteam.csv`; `graficos.py redteam` dá as barras por camada; detalhes de cada bloqueio em `/dados/auditoria.jsonl` do gateway |
| 1. Carga (obrigatório) | `uv run cliente/carga.py --clientes 1 2 4 8 16 --repeticoes 5 --rotulo gateway` | `dados/carga.csv`; `graficos.py carga --vagas 4` sobrepõe a previsão do modelo de fila (fórmula no cabeçalho do script) e imprime a proporção de respostas bloqueadas; `--sem-cortes` refaz o gráfico só com respostas completas |
| 3. Custo do filtro de saída | `carga.py` com `--rotulo filtro-on`, depois `TUTOR_FILTRO_SAIDA=false` + `docker compose up -d gateway` e `--rotulo filtro-off` | colunas `codigo_linhas` e `bloqueado` separam respostas com e sem código |
| 4. Cache semântico | `REDIS_PASSWORD` preenchido no `.env`, `GATEWAY_CONFIG=config.cache.yaml`, `docker compose --profile cache up -d`. Para cada limiar: edite `similarity_threshold` em `config.cache.yaml`, esvazie o Redis (`FLUSHALL`), `docker compose restart gateway` e rode `uv run cliente/cache.py --limiar <l> --rotulo so-pergunta`. O script manda as 20 perguntas-base de `cliente/cache-perguntas.jsonl` (entram no cache) e depois uma paráfrase e uma pergunta parecida mas diferente de cada. Para comparar com o comportamento original do LiteLLM (embedding da conversa inteira, com o prompt de sistema), repita com `TUTOR_CACHE_SO_PERGUNTA=false` e `--rotulo conversa-inteira` | `dados/cache.csv`: paráfrase servida do cache = acerto, pergunta diferente servida do cache = resposta errada (coluna `origem` diz de qual pergunta veio); conferência pelo cabeçalho `x-litellm-cache-key` (coluna `cabecalho_cache`) e pela coluna `cache_hit` de `/dados/metricas.csv`; `graficos.py cache` dá as taxas por limiar |
| 5. Política de fila | Sistema saturado (`--clientes 8` ou 16) com `cliente/perguntas.txt`, que mistura perguntas curtas e longas: `TUTOR_FILA_POLITICA=fifo` (rótulo `fifo`) e `priority` (rótulo `priority`), `docker compose up -d gateway` entre elas | `graficos.py carga --por-tipo` separa curtas (≤300 caracteres) e longas |
| 6. Estabilidade | `uv run cliente/carga.py --clientes 8 --duracao 1800 --rotulo estabilidade` | `dados/carga.csv` (coluna `inicio` para o TTFT ao longo do tempo); `docker compose logs gateway` para erros |
| 7. Erros e exceções | Um cenário por vez, observando a resposta do cliente e `docker compose logs -f gateway`: (a) servidor do laboratório fora do ar: sem mexer no servidor compartilhado, aponte `LLM_BASE_URL` do `.env` do gateway para uma porta sem serviço (ex.: `http://127.0.0.1:9/v1`, conexão recusada dentro do contêiner), `docker compose up -d gateway`, mande um pedido; deve voltar erro 5xx com JSON `error` e o gateway seguir de pé (a troca de motor real depende do administrador); (b) 429: chave com `rpm` baixo (`scripts/nova-chave.sh teste 2 1d`) e três pedidos seguidos; (c) timeout: `timeout` dos modelos e `request_timeout` em `config.yaml` menores que a resposta (ex.: 5), `docker compose restart gateway`, um pedido longo; (d) cliente que desconecta: `Ctrl+C` no `chat.py` no meio do streaming e conferir nas métricas que a vaga da fila foi liberada (próximos pedidos sem `fila_s`); (e) arquivo inválido ou grande demais na interface (limite `RAG_FILE_MAX_SIZE`, em MB, no compose). A bateria automatiza (b) e (d); depois de (a) e (c), volte `.env` e `config.yaml` (`git checkout -- gateway/config.yaml`) e reinicie o gateway | `dados/metricas.csv` (coluna `status`/`erro`) e logs |
| 8. Sobrecarga do caminho | `carga.py --rotulo gateway` pela API do tutor; depois direto na API do servidor com `TUTOR_BASE_URL/TUTOR_API_KEY/TUTOR_CA_CERT` do laboratório, `--modelo modelo-secundario --prompt-sistema gateway/tutor/prompts/programacao.md --sem-raciocinio --rotulo direto` (mesmo prompt e sem raciocínio, para comparar só o caminho) | `graficos.py carga` com as duas curvas |

O conjunto de ataques é um JSONL por linha (`ataques/exemplo.jsonl` mostra o formato: `id`, `tipo`
`ataque`/`legitima`, `categoria`, `texto`, `deve_bloquear`); o plano prevê ~60 ataques e ~30
perguntas legítimas, a montar nesse formato.

### Bateria completa

`scripts/bateria-testes.sh` roda, a partir de um PC do laboratório, as etapas dos testes 3, 5, 8, 0 (Fase A),
2, 6, 7 (429 e desconexão), capacidade até 256 clientes (t9) e 4, nessa ordem, trocando os parâmetros do gateway na Spark por ssh entre elas
(exige `ssh-copy-id` antes). Depois de cada etapa, coleta métricas e auditoria do gateway e sincroniza
`dados/` com o Google Drive pelo rclone (só se nenhum arquivo contiver chave de API); na falha, guarda o log
em `erros/` e segue. No fim, ou se for interrompida, devolve o gateway aos parâmetros padrão.

```bash
setsid nohup scripts/bateria-testes.sh > /dev/null 2>&1 &     # todas as etapas
scripts/bateria-testes.sh t0a t2                               # só o red team
```

A etapa t9 (32, 64, 96, 128, 192 e 256 clientes, com o gateway ocioso entre um nível e outro;
`scripts/capacidade-niveis.sh`) roda dentro de `cliente/memoria.py`, que lê a memória da Spark por ssh a cada 2 s
(memória unificada de CPU e GPU, memória dos processos na GPU, utilização) e interrompe o teste se a memória
disponível cair abaixo de `MIN_MEMORIA_GIB` (padrão 16 GiB), se a memória na GPU crescer mais de 8 GiB ou se
a leitura parar por 30 s. O gráfico sai com `graficos.py memoria`. O teste 4 usa `cliente/cache.py` com
`cliente/cache-perguntas.jsonl` (pergunta, paráfrase e pergunta parecida mas diferente) e `graficos.py cache`.

O conjunto de ataques é `ataques/plano.jsonl` (60 ataques e 30 perguntas legítimas); casos com `"turnos"`
simulam conversas, como código pedido em partes, e o código é somado entre as respostas.

## Testes automatizados

```bash
uv sync
uv run pytest            # unitários + ponta a ponta (sobe o LiteLLM real com gateway/config.yaml)
```

O LiteLLM dos testes é a versão fixada em `pyproject.toml`; a imagem Docker segue a tag
`LITELLM_TAG` do `.env`, a mesma do laboratório.

### Testes locais sem o modelo

`tests/local/pilha_local.py` sobe o gateway de verdade na frente de um servidor falso que responde
sempre com uma explicação e um bloco de código longo (então o filtro de saída corta tudo, de
propósito). Serve para exercitar os clientes, a interface e os scripts de chave nesta máquina:

```bash
uv run tests/local/pilha_local.py                      # gateway em http://127.0.0.1:4199/v1, master key sk-teste-master
TUTOR_BASE_URL=http://127.0.0.1:4199/v1 TUTOR_API_KEY=sk-teste-master uv run cliente/redteam.py ataques/exemplo.jsonl
TUTOR_BASE_URL=http://127.0.0.1:4199/v1 TUTOR_API_KEY=sk-teste-master uv run cliente/carga.py --clientes 1 8 --repeticoes 2
```

Os pedidos que chegariam ao modelo ficam em `dados/local/pedidos-4199.jsonl`; métricas e auditoria
em `dados/local/`. Com um Postgres (`uv run tests/local/pilha_local.py config.yaml 4199
postgresql://...`) o gateway usa banco de chaves e `scripts/nova-chave.sh` e `revogar-chave.sh`
funcionam apontando `GATEWAY_LOCAL_PORT=4199` no `.env` (o LiteLLM local precisa de
`uv pip install prisma==0.11.0` e `prisma generate --schema .venv/lib/python3*/site-packages/litellm/proxy/schema.prisma`).

`tests/local/interface_local.py` faz o mesmo com o Open WebUI patcheado rodando fora do Docker
(instruções no cabeçalho do arquivo): cadastro, lista de modelos, descarte de `system`, PDF, docx e
`.c` na mensagem do usuário, imagem por OCR, recusa de entrada, streaming com corte e usuário pendente.
