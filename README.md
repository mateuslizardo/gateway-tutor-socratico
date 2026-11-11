# Gateway

## Configuração

Copie `.env.example` para `.env` e preencha a URL, a chave de API e o identificador do modelo fornecidos pelo administrador:

```powershell
Copy-Item .env.example .env
```

O arquivo `.env` é local e ignorado pelo Git. As configurações são carregadas por `gateway.settings.get_settings()`. `N` define o número de opções de resposta solicitado ao modelo; o limite de concorrência e o limiar do cache também podem ser ajustados no `.env`.