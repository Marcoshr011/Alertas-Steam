import base64
import json
import os
import requests

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
REPO = (
    os.environ.get("GITHUB_REPO")
    or os.environ.get("GITHUB_REPOSITORY")
    or "Marcoshr011/Alertas-Steam"
)
ARQUIVO = "jogos.txt"
ARQUIVO_HISTORICO = "historico.json"


def _headers_github():
    token = os.environ.get("GITHUB_TOKEN") or GITHUB_TOKEN
    return {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json",
    }


def ler_jogos_github():
    url = f"https://api.github.com/repos/{REPO}/contents/{ARQUIVO}"
    r = requests.get(url, headers=_headers_github(), timeout=10)
    r.raise_for_status()
    dados = r.json()
    conteudo = base64.b64decode(dados["content"]).decode("utf-8")
    return conteudo, dados["sha"]


def salvar_jogos_github(novo_conteudo, sha, mensagem_commit):
    url = f"https://api.github.com/repos/{REPO}/contents/{ARQUIVO}"
    payload = {
        "message": mensagem_commit,
        "content": base64.b64encode(novo_conteudo.encode("utf-8")).decode("utf-8"),
        "sha": sha,
    }
    r = requests.put(url, json=payload, headers=_headers_github(), timeout=10)
    r.raise_for_status()


def ler_historico_github() -> tuple[dict, str | None]:
    token = os.environ.get("GITHUB_TOKEN") or GITHUB_TOKEN
    if not token:
        if os.path.exists(ARQUIVO_HISTORICO):
            try:
                with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as f:
                    dados = json.load(f)
                return (dados if isinstance(dados, dict) else {}), None
            except Exception as e:
                print(f"Aviso: falha ao ler {ARQUIVO_HISTORICO} local: {e}")
        return {}, None

    url = f"https://api.github.com/repos/{REPO}/contents/{ARQUIVO_HISTORICO}"
    r = requests.get(url, headers=_headers_github(), timeout=10)
    if r.status_code == 404:
        return {}, None
    r.raise_for_status()
    dados = r.json()
    conteudo = base64.b64decode(dados["content"]).decode("utf-8")
    historico = json.loads(conteudo) if conteudo.strip() else {}
    return (historico if isinstance(historico, dict) else {}), dados["sha"]


def salvar_historico_github(dados: dict, sha: str | None):
    token = os.environ.get("GITHUB_TOKEN") or GITHUB_TOKEN
    if not token:
        with open(ARQUIVO_HISTORICO, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)
            f.write("\n")
        return

    url = f"https://api.github.com/repos/{REPO}/contents/{ARQUIVO_HISTORICO}"
    conteudo_json = json.dumps(dados, indent=2, ensure_ascii=False) + "\n"
    payload = {
        "message": "Atualiza historico.json de alertas",
        "content": base64.b64encode(conteudo_json.encode("utf-8")).decode("utf-8"),
    }
    if sha is not None:
        payload["sha"] = sha

    r = requests.put(url, json=payload, headers=_headers_github(), timeout=10)
    r.raise_for_status()
