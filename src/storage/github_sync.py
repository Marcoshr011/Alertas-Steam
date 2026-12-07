import base64
import os
import requests

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
REPO = os.environ.get("GITHUB_REPO", "Marcoshr011/Alertas-Steam")
ARQUIVO = "jogos.txt"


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
