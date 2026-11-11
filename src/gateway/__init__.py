import sys

from pydantic import ValidationError

from gateway.settings import PROJECT_ROOT, get_settings


def main() -> None:
    # Por enquanto só valida e mostra a configuração carregada.
    # O servidor HTTP/SSE será iniciado aqui quando o framework for escolhido.
    try:
        settings = get_settings()
    except ValidationError as error:
        print(f"Configuração inválida (confira {PROJECT_ROOT / '.env'}):", file=sys.stderr)
        for problem in error.errors():
            field = ".".join(str(part) for part in problem["loc"]).upper()
            print(f"  {field}: {problem['msg']}", file=sys.stderr)
        sys.exit(1)

    print("Configuração carregada (a chave de API não é exibida):")
    for name, value in settings.model_dump(exclude={"llm_api_key"}).items():
        print(f"  {name} = {value}")
