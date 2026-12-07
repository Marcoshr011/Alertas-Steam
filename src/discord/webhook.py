import os
import requests

WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")


def enviar_alerta_discord(
    nome,
    tipo,
    preco_original,
    preco_final,
    desconto,
    app_id,
    imagem,
    validade,
    destaque="",
):
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL") or WEBHOOK_URL
    if not webhook_url:
        print("ERRO: DISCORD_WEBHOOK_URL não configurada.")
        return

    is_dlc = tipo.lower() == "dlc"
    titulo_tipo = "🧩 DLC em Promoção!" if is_dlc else "🎮 Jogo em Promoção!"
    cor_embed = 0x9B59B6 if is_dlc else 0x2ECC71
    url_loja = f"https://store.steampowered.com/app/{app_id}/"
    url_curta = f"https://s.team/a/{app_id}"
    descricao_links = f"🛒 **[Abrir página de compra na Steam]({url_loja})** • 📱 **[Link rápido App]({url_curta})**"
    descricao = f"**{destaque}**\n\n{descricao_links}" if destaque else descricao_links

    payload = {
        "embeds": [
            {
                "title": f"{titulo_tipo} {nome}",
                "url": url_loja,
                "description": descricao,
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
        resp = requests.post(webhook_url, json=payload, timeout=10)
        if resp.status_code in (200, 204):
            print(f"Alerta enviado: {nome}")
        else:
            print(f"Falha ao enviar {nome}: {resp.status_code}")
    except Exception as e:
        print(f"Erro no envio para o Discord ({nome}): {e}")
