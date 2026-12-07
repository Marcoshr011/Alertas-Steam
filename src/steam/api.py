from datetime import date, datetime, timedelta, timezone
import re
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import requests

from src.discord.webhook import enviar_alerta_discord
from src.steam.parser import carregar_jogos
from src.storage.github_sync import ler_historico_github, salvar_historico_github

try:
    FUSO_BR = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    FUSO_BR = timezone(timedelta(hours=-3))
TAMANHO_LOTE = 50

MESES_PT = {
    "janeiro": 1,
    "jan": 1,
    "fevereiro": 2,
    "fev": 2,
    "março": 3,
    "marco": 3,
    "mar": 3,
    "abril": 4,
    "abr": 4,
    "maio": 5,
    "mai": 5,
    "junho": 6,
    "jun": 6,
    "julho": 7,
    "jul": 7,
    "agosto": 8,
    "ago": 8,
    "setembro": 9,
    "set": 9,
    "outubro": 10,
    "out": 10,
    "novembro": 11,
    "nov": 11,
    "dezembro": 12,
    "dez": 12,
}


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


def converter_validade_para_iso(texto: str, referencia: datetime | None = None) -> str | None:
    agora = referencia or datetime.now(FUSO_BR)
    hoje = agora.date()

    match_hora = re.search(r"Termina em\s+(\d+):(\d{2}):(\d{2})", texto, re.IGNORECASE)
    if match_hora:
        horas = int(match_hora.group(1))
        minutos = int(match_hora.group(2))
        segundos = int(match_hora.group(3))
        data_exp = (agora + timedelta(hours=horas, minutes=minutos, seconds=segundos)).date()
        return data_exp.isoformat()

    match_data = re.search(r"(\d{1,2})\s*(?:de\s+|/)([a-zA-ZçÇ]+)\.?", texto, re.IGNORECASE)
    if match_data:
        dia = int(match_data.group(1))
        mes_str = match_data.group(2).lower()
        mes = MESES_PT.get(mes_str)
        if mes:
            ano = hoje.year + 1 if mes < hoje.month else hoje.year
            try:
                return date(ano, mes, dia).isoformat()
            except ValueError:
                return None

    return None


def buscar_fim_promocao(app_id) -> tuple[str, str | None]:
    url_loja = f"https://store.steampowered.com/app/{app_id}/?l=brazilian"
    headers = {"Accept-Language": "pt-BR,pt;q=0.9"}
    try:
        resp = requests.get(url_loja, headers=headers, timeout=10)
        match = re.search(
            r"(A promoção acaba em [^<]+|Oferta válida até [^<]+|Termina em [^<]+)",
            resp.text,
        )
        if match:
            texto = match.group(1).strip()
            return texto, converter_validade_para_iso(texto)
    except Exception:
        pass
    return "Prazo não informado pela loja", None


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


def _esta_na_reta_final(expira_em: str | None, data_hoje: date) -> bool:
    if not expira_em:
        return False
    try:
        data_expiracao = date.fromisoformat(expira_em)
        return (data_expiracao - data_hoje).days <= 3
    except ValueError:
        return False


def verificar_precos(jogos=None) -> dict:
    if jogos is None:
        jogos = carregar_jogos()
    if not jogos:
        print("Nenhum jogo válido encontrado em jogos.txt.")
        return {"verificados": 0, "em_promocao": 0, "alertas_enviados": 0}

    try:
        historico, sha_historico = ler_historico_github()
    except Exception as e:
        print(f"Aviso: falha ao ler histórico no GitHub, iniciando vazio: {e}")
        historico, sha_historico = {}, None

    historico_alterado = False
    data_hoje = datetime.now(FUSO_BR).date()

    precos = consultar_precos_em_lote(list(jogos.keys()))

    for app_id_hist in list(historico.keys()):
        dados_preco_hist = precos.get(str(app_id_hist))
        if dados_preco_hist and dados_preco_hist["desconto"] == 0:
            del historico[app_id_hist]
            historico_alterado = True
            print(f"ID {app_id_hist} removido do histórico (promoção encerrada).")

    em_promocao_alvo = 0
    para_alertar = []

    for app_id, preco_alvo in jogos.items():
        app_id_str = str(app_id)
        dados_preco = precos.get(app_id_str)
        if not dados_preco:
            print(f"ID {app_id_str}: gratuito, indisponível ou sem preço disponível.")
            continue

        preco_final = dados_preco["preco_final"]
        preco_original = dados_preco["preco_original"]
        desconto = dados_preco["desconto"]

        print(f"App {app_id_str} | Atual: R$ {preco_final:.2f} | Alvo: R$ {preco_alvo:.2f} | Desconto: {desconto}%")

        if desconto > 0 and preco_final <= preco_alvo:
            em_promocao_alvo += 1
            registro = historico.get(app_id_str)

            nova_oferta = registro is None
            queda_preco = registro is not None and preco_final < registro.get("preco", float("inf"))
            reta_final = registro is not None and _esta_na_reta_final(registro.get("expira_em"), data_hoje)

            if not (nova_oferta or queda_preco or reta_final):
                print(f"App {app_id_str} já alertado anteriormente (sem queda de preço e fora da reta final).")
                continue

            destaques = []
            if queda_preco:
                destaques.append("📉 Nova queda de preço!")
            if reta_final:
                destaques.append("⏰ Últimos dias da oferta (reta final)!")

            para_alertar.append(
                (app_id_str, preco_original, preco_final, desconto, " • ".join(destaques))
            )

    alertas_enviados = 0
    for idx, (app_id, preco_original, preco_final, desconto, destaque) in enumerate(para_alertar):
        try:
            info = consultar_appdetails(app_id)
            if not info:
                print(f"ID {app_id} não encontrado ao buscar detalhes completos.")
                continue

            nome = info.get("name", f"App {app_id}")
            tipo = info.get("type", "game")
            imagem = info.get("header_image", "")
            validade_texto, data_iso = buscar_fim_promocao(app_id)

            if not destaque and _esta_na_reta_final(data_iso, data_hoje):
                destaque = "⏰ Últimos dias da oferta (reta final)!"

            enviar_alerta_discord(
                nome,
                tipo,
                preco_original,
                preco_final,
                desconto,
                app_id,
                imagem,
                validade_texto,
                destaque=destaque,
            )
            historico[app_id] = {
                "preco": preco_final,
                "expira_em": data_iso,
            }
            historico_alterado = True
            alertas_enviados += 1
        except Exception as e:
            print(f"Erro ao consultar detalhes de {app_id}: {e}")

        if idx < len(para_alertar) - 1:
            time.sleep(1.0)

    if historico_alterado:
        try:
            salvar_historico_github(historico, sha_historico)
        except Exception as e:
            print(f"Aviso: falha ao salvar historico.json: {e}")

    return {
        "verificados": len(jogos),
        "em_promocao": em_promocao_alvo,
        "alertas_enviados": alertas_enviados,
    }


if __name__ == "__main__":
    verificar_precos()
