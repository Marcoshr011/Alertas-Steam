import os
import re


def extrair_app_id(entrada):
    match = re.search(r"store\.steampowered\.com/app/(\d+)", entrada)
    if match:
        return match.group(1)
    if entrada.strip().isdigit():
        return entrada.strip()
    return None


def extrair_id_linha(linha):
    return linha.split("#")[0].split("=")[0].strip()


def formatar_linha_jogo(app_id, preco=999.00, nome=""):
    if nome:
        return f"{app_id} = {preco:.2f} # {nome}"
    return f"{app_id} = {preco:.2f}"


def jogo_existe(linhas, app_id):
    return any(extrair_id_linha(linha) == str(app_id) for linha in linhas)


def remover_jogo(linhas, app_id):
    return [linha for linha in linhas if extrair_id_linha(linha) != str(app_id)]


def listar_linhas_jogos(conteudo):
    return [
        linha.strip()
        for linha in conteudo.splitlines()
        if linha.strip() and not linha.strip().startswith("#")
    ]


def parsear_jogos(linhas):
    jogos = {}
    for linha in linhas:
        sem_comentario = linha.split("#")[0].strip()
        if not sem_comentario:
            continue
        if "=" in sem_comentario:
            app_id, preco = sem_comentario.split("=", 1)
            try:
                jogos[app_id.strip()] = float(preco.strip().replace(",", "."))
            except ValueError:
                print(f"Linha ignorada (preço inválido): {sem_comentario}")
    return jogos


def carregar_jogos(caminho="jogos.txt"):
    if not os.path.exists(caminho):
        print(f"Arquivo {caminho} não encontrado.")
        return {}

    with open(caminho, "r", encoding="utf-8") as f:
        return parsear_jogos(f)
