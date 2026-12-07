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


TAMANHO_LOTE = 50


def consultar_precos_em_lote(app_ids: list[str], tentativas=2) -> dict:
    precos = {}
    if not app_ids:
        return precos

    for i in range(0, len(app_ids), TAMANHO_LOTE):
        bloco = [str(app_id) for app_id in app_ids[i : i + TAMANHO_LOTE]]
        url = (
            f"https://store.steampowered.com/api/appdetails"
            f"?appids={','.join(bloco)}&filters=price_overview&cc=br&l=brazilian"
        )

        for tentativa in range(tentativas):
            try:
                resp = requests.get(url, timeout=15)
                if resp.status_code == 429:
                    if tentativa < tentativas - 1:
                        print("HTTP 429 na consulta em lote. Aguardando 30s para tentar novamente...")
                        time.sleep(30)
                        continue
                    resp.raise_for_status()
                resp.raise_for_status()

                resposta = resp.json()
                for app_id in bloco:
                    dados_app = resposta.get(app_id, {})
                    if not dados_app.get("success"):
                        continue
                    data = dados_app.get("data")
                    if not isinstance(data, dict):
                        continue
                    price_overview = data.get("price_overview")
                    if not isinstance(price_overview, dict):
                        continue

                    precos[app_id] = {
                        "preco_final": price_overview["final"] / 100,
                        "preco_original": price_overview["initial"] / 100,
                        "desconto": price_overview["discount_percent"],
                    }
                break
            except Exception as e:
                print(f"Erro ao consultar lote {bloco[0]}..{bloco[-1]}: {e}")
                break

        if i + TAMANHO_LOTE < len(app_ids):
            time.sleep(1.0)

    return precos


def verificar_precos(jogos=None):
    if jogos is None:
        jogos = carregar_jogos()
    if not jogos:
        print("Nenhum jogo válido encontrado em jogos.txt.")
        return 0

    precos = consultar_precos_em_lote(list(jogos.keys()))
    em_promocao = []

    for app_id, preco_alvo in jogos.items():
        dados_preco = precos.get(str(app_id))
        if not dados_preco:
            print(f"ID {app_id}: gratuito, indisponível ou sem preço disponível.")
            continue

        preco_final = dados_preco["preco_final"]
        preco_original = dados_preco["preco_original"]
        desconto = dados_preco["desconto"]

        print(f"App {app_id} | Atual: R$ {preco_final:.2f} | Alvo: R$ {preco_alvo:.2f} | Desconto: {desconto}%")

        if desconto > 0 and preco_final <= preco_alvo:
            em_promocao.append((str(app_id), preco_original, preco_final, desconto))

    alertas_enviados = 0
    for idx, (app_id, preco_original, preco_final, desconto) in enumerate(em_promocao):
        try:
            info = consultar_appdetails(app_id)
            if not info:
                print(f"ID {app_id} não encontrado ao buscar detalhes completos.")
                continue

            nome = info.get("name", f"App {app_id}")
            tipo = info.get("type", "game")
            imagem = info.get("header_image", "")
            validade = buscar_fim_promocao(app_id)

            enviar_alerta_discord(nome, tipo, preco_original, preco_final, desconto, app_id, imagem, validade)
            alertas_enviados += 1
        except Exception as e:
            print(f"Erro ao consultar detalhes de {app_id}: {e}")

        if idx < len(em_promocao) - 1:
            time.sleep(1.0)

    return alertas_enviados


if __name__ == "__main__":
    verificar_precos()
