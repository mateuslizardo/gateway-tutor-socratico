#!/usr/bin/env bash
# Teste de capacidade nível a nível (chamado pelo bateria-testes.sh, etapa t9, dentro do cliente/memoria.py).
#
# Uso: scripts/capacidade-niveis.sh <saida.csv> <eventos.csv> <nível> [nível ...]
# Variáveis: P (python dos clientes), SPARK_SSH, SPARK_DIR, RAMPA (s, padrão 16), OCIOSO_S (padrão 60).
#
# Entre um nível e outro espera o gateway ficar ocioso: o número de linhas de /dados/metricas.csv (uma por
# pedido encerrado) parar de crescer por OCIOSO_S segundos. Pedidos que o cliente abandonou por timeout
# (10 min sem resposta) ainda podem estar na fila do gateway; se forem atendidos depois, aparecem como
# linhas novas nas métricas depois que o cliente terminou o nível, e isso fica em <eventos.csv>:
#   nivel, linhas no fim do cliente, linhas quando ocioso (diferença = pedidos atendidos sem ninguém esperando)
set -euo pipefail
SAIDA=$1; EVENTOS=$2; shift 2
RAMPA=${RAMPA:-16}; OCIOSO_S=${OCIOSO_S:-60}

linhas_metricas() {
  ssh -o BatchMode=yes -o ConnectTimeout=15 "$SPARK_SSH" "docker exec tutor-gateway sh -c 'wc -l < /dados/metricas.csv'"
}

esperar_ocioso() {
  local antes depois inicio=$SECONDS
  antes=$(linhas_metricas)
  while true; do
    sleep "$OCIOSO_S"
    depois=$(linhas_metricas)
    [ "$depois" = "$antes" ] && { echo "$depois"; return; }
    antes=$depois
    if [ $((SECONDS - inicio)) -gt 2400 ]; then echo "$depois"; return; fi  # 40 min: segue mesmo assim
  done
}

[ -f "$EVENTOS" ] || echo "nivel,metricas_fim_cliente,metricas_ocioso,atendidos_apos_cliente,quando" > "$EVENTOS"
esperar_ocioso > /dev/null
for nivel in "$@"; do
  echo "== $nivel clientes ($(date +%T))"
  "$P" cliente/carga.py --clientes "$nivel" --repeticoes 1 --rampa "$RAMPA" --rotulo capacidade --saida "$SAIDA"
  fim=$(linhas_metricas)
  ocioso=$(esperar_ocioso)
  echo "$nivel,$fim,$ocioso,$((ocioso - fim)),$(date -Is)" >> "$EVENTOS"
  echo "   gateway ocioso; pedidos atendidos depois que o cliente terminou: $((ocioso - fim))"
done
