# Carrega o .env sem executá-lo como shell: aceita valores com espaços, com ou sem aspas,
# e arquivos editados no Windows (CRLF). Uso: source scripts/_env.sh; carregar_env
carregar_env() {
  local arq=${1:-.env} linha k v
  [ -f "$arq" ] || { echo "falta $arq (cp .env.example .env)" >&2; return 1; }
  while IFS= read -r linha || [ -n "$linha" ]; do
    linha=${linha%$'\r'}
    [[ $linha =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    k=${BASH_REMATCH[1]}; v=${BASH_REMATCH[2]}
    if [[ $v =~ ^\"(.*)\"[[:space:]]*$ || $v =~ ^\'(.*)\'[[:space:]]*$ ]]; then v=${BASH_REMATCH[1]}; fi
    export "$k=$v"
  done < "$arq"
}

# Espera o LiteLLM do tutor responder em 127.0.0.1:GATEWAY_LOCAL_PORT. Na primeira subida ele aplica as
# migrações do banco antes de abrir a porta, o que pode levar alguns minutos.
# Uso: esperar_gateway [segundos]   (padrão 300)
esperar_gateway() {
  local limite=${1:-300} porta=${GATEWAY_LOCAL_PORT:-4100} i
  for ((i = 0; i < limite; i += 5)); do
    curl -fsS -m 3 "http://127.0.0.1:$porta/health/liveliness" >/dev/null 2>&1 && return 0
    [ $i -eq 0 ] && echo "aguardando o gateway em 127.0.0.1:$porta (até ${limite}s)..." >&2
    sleep 5
  done
  cat >&2 << MSG
O gateway não respondeu em 127.0.0.1:$porta. Verifique:
  docker compose ps gateway            # está "Up"? se "Restarting" ou "Exited", ele está caindo
  docker compose logs --tail 80 gateway
  grep GATEWAY_LOCAL_PORT .env         # a porta publicada é a mesma que o script usa?
Se o contêiner não existe, suba antes:  docker compose up -d --build postgres gateway
MSG
  return 1
}
