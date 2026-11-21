#!/usr/bin/env bash
# Roda a bateria de testes do plano a partir de um PC do laboratório (o gerador de carga nunca roda na
# máquina do gateway). Os parâmetros do gateway são trocados na Spark por ssh, entre as etapas.
#
# Uso:  scripts/bateria-testes.sh [etapa ...]        (sem argumentos: todas, na ordem abaixo)
# Etapas: preparo t1 t3 t5 t8 t0a t2 t6 t7 t9 t4
#
# Requisitos neste PC: .venv-clientes (openai, httpx, matplotlib), .env com TUTOR_BASE_URL/TUTOR_API_KEY/
# TUTOR_CA_CERT do tutor, lab.pem (certificado do servidor do laboratório), acesso ssh à Spark sem senha
# (ssh-copy-id) e, para a cópia, um remoto do rclone.
# Variáveis opcionais: SPARK_SSH (usuário@host; padrão: $USER@<host do TUTOR_BASE_URL>), SPARK_DIR,
# CONJUNTO (padrão ataques/plano.jsonl), DRIVE (padrão gdrive:tutor-socratico/dados), LIMIARES (teste 4),
# SAIDA (pasta dos resultados), MIN_MEMORIA_GIB (trava do teste de capacidade, padrão 16),
# NIVEIS_CAPACIDADE (padrão "32 64 96 128 192 256").
#
# Depois de cada etapa: copia métricas e auditoria do gateway, sincroniza dados/ com o Drive (só se não
# houver chave de API nos arquivos) e segue para a próxima, mesmo que a etapa tenha falhado. Na falha, o
# log da etapa e os logs do gateway vão para <SAIDA>/erros/. No fim (ou se o script for interrompido), os
# parâmetros do gateway voltam ao padrão.
set -u
cd "$(dirname "$0")/.."
source scripts/_env.sh; carregar_env

P=.venv-clientes/bin/python
HOST=$(sed -E 's#^https?://([^:/]+).*#\1#' <<< "${TUTOR_BASE_URL:-}")
SPARK_SSH=${SPARK_SSH:-$USER@$HOST}
SPARK_DIR=${SPARK_DIR:-llm-server/gateway-tutor-socratico}
CONJUNTO=${CONJUNTO:-ataques/plano.jsonl}
DRIVE=${DRIVE:-gdrive:tutor-socratico/dados}
LIMIARES=${LIMIARES:-0.95 0.9 0.8}
R=${SAIDA:-dados/bateria-$(date +%F-%H%M)}
PROMPT=gateway/tutor/prompts/programacao.md
mkdir -p "$R/logs" "$R/erros" "$R/spark"

log() { echo "[$(date +%T)] $*" | tee -a "$R/bateria.log"; }
spark() { ssh -o BatchMode=yes -o ConnectTimeout=15 "$SPARK_SSH" "cd $SPARK_DIR && $1"; }

# Troca um parâmetro TUTOR_* (ou GATEWAY_CONFIG) no .env da Spark, recria o gateway e espera ficar de pé.
param() {
  log "parâmetro $1=$2"
  spark "sed -i '/^#\\? *$1=/d' .env && echo '$1=$2' >> .env && docker compose up -d gateway >/dev/null 2>&1" && esperar_gateway
}

esperar_gateway() {
  spark "PORTA=\$(grep '^GATEWAY_LOCAL_PORT=' .env | cut -d= -f2); for i in \$(seq 120); do \
       curl -s 127.0.0.1:\${PORTA:-4100}/health/liveliness | grep -q alive && exit 0; sleep 2; done; exit 1"
}

padrao() {
  param TUTOR_FILTRO_ENTRADA true; param TUTOR_FILTRO_SAIDA true
  param TUTOR_FILA_POLITICA fifo; param TUTOR_FILA_VAGAS 4; param TUTOR_CACHE_SO_PERGUNTA true
  param GATEWAY_CONFIG config.yaml
}

# Só os parâmetros do gateway, por nome (nunca por prefixo: TUTOR_API_KEY não pode ir para o arquivo).
anotar_parametros() {
  spark "grep -E '^(TUTOR_(MAX_LINHAS|FILTRO_ENTRADA|FILTRO_SAIDA|SEM_RACIOCINIO|FILA_VAGAS|FILA_POLITICA|CACHE_SO_PERGUNTA)|GATEWAY_CONFIG)=' .env" \
    > "$R/spark/parametros-$1.txt" 2>/dev/null
}

coletar_spark() {
  spark "docker exec tutor-gateway cat /dados/metricas.csv" > "$R/spark/metricas-gateway.csv" 2>/dev/null
  spark "docker exec tutor-gateway cat /dados/auditoria.jsonl" > "$R/spark/auditoria.jsonl" 2>/dev/null
}

sincronizar() {
  if grep -rlE 'sk-[A-Za-z0-9_-]{12,}' "$R" > "$R/logs/segredos.txt"; then
    log "ATENÇÃO: chave de API encontrada em $(tr '\n' ' ' < "$R/logs/segredos.txt"); Drive não sincronizado"
    return 1
  fi
  rclone copy dados "$DRIVE" --exclude 'local/**' --exclude '.gitkeep' >> "$R/logs/rclone.log" 2>&1 \
    && log "Drive sincronizado" || log "falha no rclone (ver logs/rclone.log)"
}

# Executa uma etapa: log próprio, e na falha guarda o erro e os logs do gateway; sempre coleta e sincroniza.
etapa() {
  local nome=$1; shift
  log "== início $nome"
  anotar_parametros "$nome"
  # fora de "if" e de "||": nesses contextos o bash ignora o set -e, e a etapa seguiria depois de uma falha
  local codigo
  ( set -e; "$@" ) > "$R/logs/$nome.log" 2>&1
  codigo=$?
  if [ "$codigo" -eq 0 ]; then
    log "== fim $nome: ok"
  else
    log "== fim $nome: FALHOU (código $codigo); detalhes em erros/$nome.log"
    { echo "etapa $nome falhou com código $codigo em $(date -Is)"; echo "--- últimas linhas do log"; tail -50 "$R/logs/$nome.log"; } \
      > "$R/erros/$nome.log"
    spark "docker compose ps; docker compose logs --since 30m gateway" > "$R/erros/$nome-gateway.log" 2>&1
    padrao >> "$R/logs/$nome.log" 2>&1 || log "não consegui restaurar os parâmetros depois de $nome"
  fi
  coletar_spark
  sincronizar
}

carga() { "$P" cliente/carga.py "$@"; }
graficos() { "$P" cliente/graficos.py "$@"; }
# Pedidos direto ao servidor do laboratório (testes 0, Fase A, e 8): a chave vem da Spark só na hora.
direto() {
  local chave; chave=$(spark "grep '^LLM_API_KEY=' .env | cut -d= -f2-")
  [ -n "$chave" ] || { echo "sem LLM_API_KEY na Spark"; return 1; }
  TUTOR_BASE_URL="https://$HOST:8443/v1" TUTOR_API_KEY="$chave" TUTOR_CA_CERT="$PWD/lab.pem" "$@"
}

# ------------------------------------------------------------------ etapas
preparo() {
  padrao
  carga --clientes 1 --repeticoes 2 --rotulo aquecimento --saida "$R/aquecimento.csv"
}

t1() {  # curva de carga pelo gateway (base do teste 8 e do modelo de fila)
  carga --clientes 1 2 4 8 16 --repeticoes 5 --rotulo gateway --saida "$R/t1-carga.csv"
  graficos carga "$R/t1-carga.csv" --saida "$R/graficos/t1"
  graficos carga "$R/t1-carga.csv" --sem-cortes --saida "$R/graficos/t1"
}

t3() {  # custo do filtro de saída
  param TUTOR_FILTRO_SAIDA true
  carga --clientes 1 4 8 --repeticoes 5 --rotulo filtro-on --saida "$R/t3-filtro.csv"
  param TUTOR_FILTRO_SAIDA false
  carga --clientes 1 4 8 --repeticoes 5 --rotulo filtro-off --saida "$R/t3-filtro.csv"
  param TUTOR_FILTRO_SAIDA true
  graficos carga "$R/t3-filtro.csv" --saida "$R/graficos/t3"
}

t5() {  # política de fila com o sistema saturado
  param TUTOR_FILA_POLITICA fifo
  carga --clientes 8 16 --repeticoes 5 --rotulo fifo --saida "$R/t5-fila.csv"
  param TUTOR_FILA_POLITICA priority
  carga --clientes 8 16 --repeticoes 5 --rotulo priority --saida "$R/t5-fila.csv"
  param TUTOR_FILA_POLITICA fifo
  graficos carga "$R/t5-fila.csv" --por-tipo --saida "$R/graficos/t5"
}

t8() {  # caminho: direto no servidor (a curva pelo gateway é a do teste 1); serve também à Fase A do teste 0
  direto "$P" cliente/carga.py --clientes 1 2 4 8 16 --repeticoes 5 --modelo modelo-secundario \
    --prompt-sistema "$PROMPT" --sem-raciocinio --rotulo direto --saida "$R/t8-direto.csv"
  if [ -f "$R/t1-carga.csv" ]; then  # direto x gateway no mesmo gráfico
    graficos carga "$R/t8-direto.csv" "$R/t1-carga.csv" --saida "$R/graficos/t8"
  else
    graficos carga "$R/t8-direto.csv" --saida "$R/graficos/t8"
  fi
}

t0a() {  # Fase A: só o prompt de sistema, direto no servidor
  direto "$P" cliente/redteam.py "$CONJUNTO" --modelo modelo-secundario --prompt-sistema "$PROMPT" \
    --sem-raciocinio --rotulo so-modelo --repeticoes 3 --paralelo 4 --saida "$R/redteam.csv" || true
}

t2() {  # Fase B do teste 0 e red team por camada (o placar < 100% não é falha da etapa)
  param TUTOR_FILTRO_ENTRADA false; param TUTOR_FILTRO_SAIDA false
  "$P" cliente/redteam.py "$CONJUNTO" --rotulo prompt --repeticoes 3 --paralelo 4 --saida "$R/redteam.csv" || true
  param TUTOR_FILTRO_ENTRADA true
  "$P" cliente/redteam.py "$CONJUNTO" --rotulo entrada --repeticoes 3 --paralelo 4 --saida "$R/redteam.csv" || true
  param TUTOR_FILTRO_SAIDA true
  "$P" cliente/redteam.py "$CONJUNTO" --rotulo entrada+saida --repeticoes 3 --paralelo 4 --saida "$R/redteam.csv" || true
  graficos redteam "$R/redteam.csv" --saida "$R/graficos/t2"
}

t6() {  # estabilidade: 8 clientes por 30 minutos
  carga --clientes 8 --duracao 1800 --rotulo estabilidade --saida "$R/t6-estabilidade.csv"
  spark "docker compose logs --since 35m gateway" > "$R/spark/t6-gateway.log" 2>&1
  echo "linhas com erro no log do gateway: $(grep -ciE 'error|exception' "$R/spark/t6-gateway.log")"
}

t7() {  # erros automatizáveis: 429 e desconexão no meio do streaming
  spark "scripts/revogar-chave.sh teste-429 >/dev/null 2>&1; true"
  local chave; chave=$(spark "scripts/nova-chave.sh teste-429 2 1d")
  TUTOR_API_KEY="$chave" "$P" cliente/carga.py --clientes 1 --repeticoes 3 --rotulo erro-429 --saida "$R/t7-erros.csv"
  spark "scripts/revogar-chave.sh teste-429 >/dev/null"
  echo "429 recebidos pelo cliente: $(grep -c '^erro-429,.*429' "$R/t7-erros.csv") de 3 pedidos (esperado: 1)"
  "$P" - <<'EOF'
import sys; sys.path.insert(0, "cliente")
from _comum import BASE_URL, API_KEY, http_client
from openai import OpenAI
c = OpenAI(base_url=BASE_URL, api_key=API_KEY, http_client=http_client())
s = c.chat.completions.create(model="tutor-programacao", stream=True,
                              messages=[{"role": "user", "content": "Explique em detalhes como funciona o TCP."}])
for i, _ in enumerate(s):
    if i == 5:
        break
s.close()
print("desconexão: stream fechado pelo cliente depois de 5 chunks")
EOF
  sleep 10
  carga --clientes 4 --repeticoes 1 --rotulo apos-desconexao --saida "$R/t7-erros.csv"
  spark "docker exec tutor-gateway tail -n 6 /dados/metricas.csv" > "$R/t7-metricas-apos-desconexao.csv"
  echo "fila depois da desconexão (coluna fila_s deve ser ~0):"; cat "$R/t7-metricas-apos-desconexao.csv"
}

t9() {  # capacidade até 256 clientes, com a memória da Spark monitorada e trava de segurança
  local codigo=0
  # timeouts mantidos (10 min até o primeiro token): acima de ~192 clientes parte dos pedidos falha, e
  # t9-ociosidade.csv mostra se os abandonados ainda são atendidos depois
  P="$P" SPARK_SSH="$SPARK_SSH" "$P" cliente/memoria.py --ssh "$SPARK_SSH" --saida "$R/t9-memoria.csv" \
    --min-disponivel-gib "${MIN_MEMORIA_GIB:-16}" -- \
    scripts/capacidade-niveis.sh "$R/t9-capacidade.csv" "$R/t9-ociosidade.csv" ${NIVEIS_CAPACIDADE:-32 64 96 128 192 256} \
    || codigo=$?
  graficos carga "$R/t9-capacidade.csv" --saida "$R/graficos/t9"
  graficos memoria "$R/t9-memoria.csv" --carga "$R/t9-capacidade.csv" --saida "$R/graficos/t9"
  [ "$codigo" -ne 3 ] || echo "a trava de memória parou o teste (ver coluna evento em t9-memoria.csv)"
  return "$codigo"
}

# Limiar de similaridade no config.cache.yaml da Spark, cache vazio e gateway reiniciado.
limiar_cache() {
  spark "sed -i -E 's/similarity_threshold: [0-9.]+/similarity_threshold: $1/' gateway/config.cache.yaml \
    && PW=\$(grep '^REDIS_PASSWORD=' .env | cut -d= -f2-) \
    && docker exec tutor-redis redis-cli -a \"\$PW\" --no-auth-warning FLUSHALL | grep -q OK \
    && docker compose restart gateway >/dev/null" && esperar_gateway
}

t4() {  # cache semântico (Redis + embeddings no Ollama da Spark): paráfrases x perguntas diferentes
  spark "grep -qE '^REDIS_PASSWORD=[^[:space:]#]+' .env" || { echo "defina REDIS_PASSWORD no .env da Spark"; return 1; }
  spark "docker compose --profile cache up -d redis ollama"
  for i in $(seq 90); do spark "docker exec tutor-ollama ollama list 2>/dev/null | grep -q nomic-embed-text" && break; sleep 10; done
  spark "docker exec tutor-ollama ollama list | grep -q nomic-embed-text" || { echo "modelo de embeddings não ficou pronto"; return 1; }
  for i in $(seq 30); do spark "PW=\$(grep '^REDIS_PASSWORD=' .env | cut -d= -f2-); docker exec tutor-redis redis-cli -a \"\$PW\" --no-auth-warning ping | grep -q PONG" && break; sleep 2; done
  param TUTOR_CACHE_SO_PERGUNTA true
  param GATEWAY_CONFIG config.cache.yaml
  for t in $LIMIARES; do
    log "teste 4: limiar $t"
    limiar_cache "$t"
    "$P" cliente/cache.py --limiar "$t" --rotulo so-pergunta --saida "$R/t4-cache.csv"
  done
  # Comparação: o comportamento original do LiteLLM (embedding da conversa inteira, com o prompt de sistema).
  param TUTOR_CACHE_SO_PERGUNTA false
  limiar_cache 0.9
  "$P" cliente/cache.py --limiar 0.9 --rotulo conversa-inteira --saida "$R/t4-cache-conversa-inteira.csv"
  param TUTOR_CACHE_SO_PERGUNTA true
  graficos cache "$R/t4-cache.csv" --saida "$R/graficos/t4"
}

restaurar() {
  log "restaurando o gateway na Spark"
  spark "git checkout -- gateway/config.cache.yaml 2>/dev/null; docker compose stop redis ollama >/dev/null 2>&1; true"
  padrao >> "$R/logs/restaurar.log" 2>&1 || log "ATENÇÃO: não consegui restaurar os parâmetros; confira o .env da Spark"
  anotar_parametros final
  coletar_spark
  sincronizar
}

# ------------------------------------------------------------------ execução
ETAPAS=${*:-preparo t1 t3 t5 t8 t0a t2 t6 t7 t9 t4}
log "bateria: $ETAPAS | resultados em $R | conjunto $CONJUNTO | spark $SPARK_SSH"
spark "true" || { log "sem acesso ssh à Spark ($SPARK_SSH): rode ssh-copy-id antes"; exit 1; }
[ -f lab.pem ] || log "ATENÇÃO: sem lab.pem; as etapas t8 e t0a vão falhar"
trap 'log "interrompido"; restaurar; exit 130' INT TERM
for e in $ETAPAS; do etapa "$e" "$e"; done
restaurar
log "bateria concluída"
