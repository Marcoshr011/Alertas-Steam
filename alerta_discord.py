import os
import re
import time
import requests

WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")


def parsear_jogos(linhas):
    jogos = {}
    for linha in linhas:
        linha = linha.split("#")[0].strip()
        if not linha:
            continue
        if "=" in linha:
            app_id, preco = linha.split("=", 1)
            try:
                jogos[app_id.strip()] = float(preco.strip().replace(",", "."))
            except ValueError:
                print(f"Linha ignorada (preço inválido): {linha}")
    return jogos


def carregar_jogos(caminho="jogos.txt"):
    if not os.path.exists(caminho):
        print(f"Arquivo {caminho} não encontrado.")
        return {}

    with open(caminho, "r", encoding="utf-8") as f:
        return parsear_jogos(f)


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


def enviar_alerta_discord(nome, tipo, preco_original, preco_final, desconto, app_id, imagem, validade):
    if not WEBHOOK_URL:
        print("ERRO: DISCORD_WEBHOOK_URL não configurada.")
        return

    is_dlc = tipo.lower() == "dlc"
    titulo_tipo = "🧩 DLC em Promoção!" if is_dlc else "🎮 Jogo em Promoção!"
    cor_embed = 0x9B59B6 if is_dlc else 0x2ECC71
    url_loja = f"https://store.steampowered.com/app/{app_id}/"
    url_curta = f"https://s.team/a/{app_id}"

    payload = {
        "embeds": [
            {
                "title": f"{titulo_tipo} {nome}",
                "url": url_loja,
                "description": f"🛒 **[Abrir página de compra na Steam]({url_loja})** • 📱 **[Link rápido App]({url_curta})**",
                "color": cor_embed,
                "thumbnail": {"url": imagem},
                "fields": [
                    {"name": "💰 Preço Atual", "value": f"**R$ {preco_final:.2f}**", "inline": True},
                    {"name": "🏷️ Preço Original", "value": f"~~R$ {preco_original:.2f}~~", "inline": True},
                    {"name": "🔥 Desconto", "value": f"**-{desconto}%**", "inline": True},
                    {"name": "⏳ Validade da Oferta", "value": validade, "inline": False},
                ],
                "footer": {"text": "Monitoramento Automático Steam"},
            }
        ]
    }

    try:
        resp = requests.post(WEBHOOK_URL, json=payload, timeout=10)
        if resp.status_code in (200, 204):
            print(f"Alerta enviado: {nome}")
        else:
            print(f"Falha ao enviar {nome}: {resp.status_code}")
    except Exception as e:
        print(f"Erro no envio para o Discord ({nome}): {e}")


def verificar_precos(jogos=None):
    if jogos is None:
        jogos = carregar_jogos()
    if not jogos:
        print("Nenhum jogo válido encontrado em jogos.txt.")
        return

    for app_id, preco_alvo in jogos.items():
        url = f"https://store.steampowered.com/api/appdetails?appids={app_id}&cc=br&l=brazilian"
        try:
            resposta = requests.get(url, timeout=10).json()
            dados_app = resposta.get(str(app_id), {})

            if not dados_app.get("success"):
                print(f"ID {app_id} não encontrado ou indisponível.")
                time.sleep(1.5)
                continue

            info = dados_app["data"]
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
