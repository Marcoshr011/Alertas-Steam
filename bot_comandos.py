import asyncio
import os
import re
import base64
import threading
from datetime import time as dt_time
from http.server import HTTPServer, BaseHTTPRequestHandler
from zoneinfo import ZoneInfo
import requests
import discord
from discord import app_commands
from discord.ext import tasks

from alerta_discord import parsear_jogos, verificar_precos

DISCORD_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
REPO = "Marcoshr011/Alerta-de-preco-steam"
ARQUIVO = "jogos.txt"

intents = discord.Intents.default()
bot = discord.Client(intents=intents)
tree = app_commands.CommandTree(bot)

def ler_jogos_github():
    url = f"https://api.github.com/repos/{REPO}/contents/{ARQUIVO}"
    headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    r = requests.get(url, headers=headers)
    r.raise_for_status()
    dados = r.json()
    conteudo = base64.b64decode(dados["content"]).decode("utf-8")
    return conteudo, dados["sha"]

def salvar_jogos_github(novo_conteudo, sha, mensagem_commit):
    url = f"https://api.github.com/repos/{REPO}/contents/{ARQUIVO}"
    headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    payload = {
        "message": mensagem_commit,
        "content": base64.b64encode(novo_conteudo.encode("utf-8")).decode("utf-8"),
        "sha": sha,
    }
    r = requests.put(url, json=payload, headers=headers)
    r.raise_for_status()

def extrair_app_id(entrada):
    match = re.search(r"store\.steampowered\.com/app/(\d+)", entrada)
    if match:
        return match.group(1)
    if entrada.strip().isdigit():
        return entrada.strip()
    return None

@tree.command(name="steam-lista", description="Mostra os jogos monitorados no jogos.txt")
async def cmd_lista(interaction: discord.Interaction):
    await interaction.response.defer()
    try:
        conteudo, _ = ler_jogos_github()
        linhas = [l.strip() for l in conteudo.splitlines() if l.strip() and not l.strip().startswith("#")]
        texto = "\n".join(f"• `{l}`" for l in linhas) if linhas else "Nenhum jogo cadastrado."
        await interaction.followup.send(f"**Jogos monitorados ({len(linhas)}):**\n{texto}")
    except Exception as e:
        await interaction.followup.send(f"Erro ao ler lista: `{e}`")

@tree.command(name="steam-adicionar", description="Adiciona um jogo por ID ou link da Steam")
@app_commands.describe(jogo="Link da Steam ou AppID (ex: 1174180)", nome="Nome opcional para comentário")
async def cmd_adicionar(interaction: discord.Interaction, jogo: str, nome: str = ""):
    await interaction.response.defer()
    app_id = extrair_app_id(jogo)
    if not app_id:
        await interaction.followup.send("Envie um ID numérico válido ou link da loja Steam.")
        return
    try:
        conteudo, sha = ler_jogos_github()
        linhas = conteudo.splitlines()
        for l in linhas:
            if l.split("#")[0].strip() == app_id:
                await interaction.followup.send(f"O ID `{app_id}` já está na lista.")
                return
        nova_linha = f"{app_id} # {nome}" if nome else app_id
        linhas.append(nova_linha)
        salvar_jogos_github("\n".join(linhas) + "\n", sha, f"Adiciona {app_id} via Discord")
        await interaction.followup.send(f"Adicionado: `{nova_linha}`")
    except Exception as e:
        await interaction.followup.send(f"Erro ao salvar no GitHub: `{e}`")

@tree.command(name="steam-remover", description="Remove um jogo pelo ID ou link da Steam")
@app_commands.describe(jogo="Link da Steam ou AppID para remover")
async def cmd_remover(interaction: discord.Interaction, jogo: str):
    await interaction.response.defer()
    app_id = extrair_app_id(jogo)
    if not app_id:
        await interaction.followup.send("Envie um ID numérico válido ou link da loja Steam.")
        return
    try:
        conteudo, sha = ler_jogos_github()
        linhas = conteudo.splitlines()
        novas = [l for l in linhas if l.split("#")[0].strip() != app_id]
        if len(novas) == len(linhas):
            await interaction.followup.send(f"ID `{app_id}` não encontrado na lista.")
            return
        salvar_jogos_github("\n".join(novas) + "\n", sha, f"Remove {app_id} via Discord")
        await interaction.followup.send(f"Removido ID `{app_id}` com sucesso.")
    except Exception as e:
        await interaction.followup.send(f"Erro ao atualizar no GitHub: `{e}`")

FUSO_STEAM = ZoneInfo("America/Los_Angeles")
HORARIO_ATUALIZACAO_STEAM = dt_time(hour=10, minute=5, tzinfo=FUSO_STEAM)

def executar_verificacao():
    jogos = None
    if GITHUB_TOKEN:
        try:
            conteudo, _ = ler_jogos_github()
            jogos = parsear_jogos(conteudo.splitlines())
        except Exception as e:
            print(f"Aviso: falha ao ler jogos.txt do GitHub, usando arquivo local: {e}")
    verificar_precos(jogos)

@tasks.loop(time=HORARIO_ATUALIZACAO_STEAM)
async def verificar_precos_agendado():
    print("Iniciando verificação agendada de preços na Steam...")
    try:
        await asyncio.to_thread(executar_verificacao)
    except Exception as e:
        print(f"Erro na verificação agendada: {e}")

@bot.event
async def on_ready():
    await tree.sync()
    if not verificar_precos_agendado.is_running():
        verificar_precos_agendado.start()
    print(f"Bot conectado como {bot.user}")

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

def iniciar_servidor_web():
    porta = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", porta), HealthHandler).serve_forever()

if __name__ == "__main__":
    threading.Thread(target=iniciar_servidor_web, daemon=True).start()
    bot.run(DISCORD_TOKEN)
