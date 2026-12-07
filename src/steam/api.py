import re
import time
import requests

from src.discord.webhook import enviar_alerta_discord
from src.steam.parser import carregar_jogos


def consultar_appdetails(app_id, tentativas=2):
    url = f"https://store.steampowered.com/api/appdetails?appids={app_id}&cc=br&l=brazilian"
    for tentativa in range(tentativas):
        resp = requests.get(url, timeout=10)
        if resp.status_code == 429:
            if tentativa < tentativas - 1:
                print(f"HTTP 429 ao consultar {app_id}. Aguardando 30s para tentar novamente...")
                time.sleep(30)
                continue
            resp.raise_for_status()
        resp.raise_for_status()
        resposta = resp.json()
        dados_app = resposta.get(str(app_id), {})
        if not dados_app.get("success"):
            return None
        return dados_app.get("data")
    return None


def buscar_nome_jogo(app_id):
    try:
        info = consultar_appdetails(app_id)
        if info:
            return info.get("name", "")
    except Exception as e:
        print(f"Erro ao buscar nome do App {app_id}: {e}")
    return ""


def buscar_fim_promocao(app_id):
    url_loja = f"https://store.steampowered.com/app/{app_id}/?l=brazilian"
    headers = {"Accept-Language": "pt-BR,pt;q=0.9"}
    try:
        resp = requests.get(url_loja, headers=headers, timeout=10)
        match = re.search(
            r"(A promoção acaba em [^<]+|Oferta válida até [^<]+|Termina em [^<]+)",
            resp.text,
        )
        if match:
            return match.group(1).strip()
    except Exception:
        pass
    return "Prazo não informado pela loja"


def verificar_precos(jogos=None):
    if jogos is None:
        jogos = carregar_jogos()
    if not jogos:
        print("Nenhum jogo válido encontrado em jogos.txt.")
        return

    for app_id, preco_alvo in jogos.items():
        try:
            info = consultar_appdetails(app_id)
            if not info:
                print(f"ID {app_id} não encontrado ou indisponível.")
                time.sleep(1.5)
                continue

            nome = info.get("name", f"App {app_id}")
            tipo = info.get("type", "game")
            imagem = info.get("header_image", "")
            price_overview = info.get("price_overview")

            if not price_overview:
                print(f"{nome}: gratuito ou sem preço disponível.")
                time.sleep(1.5)
                continue

            preco_final = price_overview["final"] / 100
            preco_original = price_overview["initial"] / 100
            desconto = price_overview["discount_percent"]

            print(f"{nome} | Atual: R$ {preco_final:.2f} | Alvo: R$ {preco_alvo:.2f} | Desconto: {desconto}%")

            if desconto > 0 and preco_final <= preco_alvo:
                validade = buscar_fim_promocao(app_id)
                enviar_alerta_discord(nome, tipo, preco_original, preco_final, desconto, app_id, imagem, validade)

        except Exception as e:
            print(f"Erro ao consultar {app_id}: {e}")

        time.sleep(1.5)


if __name__ == "__main__":
    verificar_precos()
