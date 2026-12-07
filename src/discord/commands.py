import asyncio
import os
from datetime import time as dt_time
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

from src.steam.api import buscar_nome_jogo, consultar_appdetails, verificar_precos
from src.steam.parser import (
    extrair_app_id,
    formatar_linha_jogo,
    jogo_existe,
    listar_linhas_jogos,
    parsear_jogos,
    remover_jogo,
)
from src.storage.github_sync import ler_jogos_github, salvar_jogos_github

FUSO_STEAM = ZoneInfo("America/Los_Angeles")
HORARIO_ATUALIZACAO_STEAM = dt_time(hour=10, minute=5, tzinfo=FUSO_STEAM)

intents = discord.Intents.default()
bot = discord.Client(intents=intents)
tree = app_commands.CommandTree(bot)


def executar_verificacao():
    jogos = None
    if os.environ.get("GITHUB_TOKEN"):
        try:
            conteudo, _ = ler_jogos_github()
            jogos = parsear_jogos(conteudo.splitlines())
        except Exception as e:
            print(f"Aviso: falha ao ler jogos.txt do GitHub, usando arquivo local: {e}")
    return verificar_precos(jogos)


@tree.command(name="steam-lista", description="Mostra os jogos monitorados no jogos.txt")
async def cmd_lista(interaction: discord.Interaction):
    await interaction.response.defer()
    try:
        conteudo, _ = await asyncio.to_thread(ler_jogos_github)
        linhas = listar_linhas_jogos(conteudo)
        texto = "\n".join(f"• `{l}`" for l in linhas) if linhas else "Nenhum jogo cadastrado."
        await interaction.followup.send(f"**Jogos monitorados ({len(linhas)}):**\n{texto}")
    except Exception as e:
        await interaction.followup.send(f"Erro ao ler lista: `{e}`")


@tree.command(name="steam-adicionar", description="Adiciona um jogo por ID ou link da Steam")
@app_commands.describe(
    jogo="Link da Steam ou AppID (ex: 1174180)",
    preco_alvo="Preço máximo desejado em R$ (padrão: 999.00)",
    nome="Nome opcional (se omitido, busca automaticamente na Steam)",
)
async def cmd_adicionar(
    interaction: discord.Interaction,
    jogo: str,
    preco_alvo: float = 999.00,
    nome: str = "",
):
    await interaction.response.defer()
    app_id = extrair_app_id(jogo)
    if not app_id:
        await interaction.followup.send("Envie um ID numérico válido ou link da loja Steam.")
        return
    try:
        conteudo, sha = await asyncio.to_thread(ler_jogos_github)
        linhas = conteudo.splitlines()
        if jogo_existe(linhas, app_id):
            await interaction.followup.send(f"O ID `{app_id}` já está na lista.")
            return

        nome_final = nome.strip()
        if not nome_final:
            nome_final = await asyncio.to_thread(buscar_nome_jogo, app_id)

        nova_linha = formatar_linha_jogo(app_id, preco_alvo, nome_final)
        linhas.append(nova_linha)
        await asyncio.to_thread(
            salvar_jogos_github,
            "\n".join(linhas) + "\n",
            sha,
            f"Adiciona {app_id} via Discord",
        )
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
        conteudo, sha = await asyncio.to_thread(ler_jogos_github)
        linhas = conteudo.splitlines()
        novas = remover_jogo(linhas, app_id)
        if len(novas) == len(linhas):
            await interaction.followup.send(f"ID `{app_id}` não encontrado na lista.")
            return
        await asyncio.to_thread(
            salvar_jogos_github,
            "\n".join(novas) + "\n",
            sha,
            f"Remove {app_id} via Discord",
        )
        await interaction.followup.send(f"Removido ID `{app_id}` com sucesso.")
    except Exception as e:
        await interaction.followup.send(f"Erro ao atualizar no GitHub: `{e}`")


@tree.command(name="steam-preco", description="Consulta o preço atual de um jogo na Steam")
@app_commands.describe(jogo="Link da Steam ou AppID (ex: 1174180)")
async def cmd_preco(interaction: discord.Interaction, jogo: str):
    await interaction.response.defer()
    app_id = extrair_app_id(jogo)
    if not app_id:
        await interaction.followup.send("Envie um ID numérico válido ou link da loja Steam.")
        return
    try:
        info = await asyncio.to_thread(consultar_appdetails, app_id)
        if not info:
            await interaction.followup.send(f"AppID `{app_id}` não encontrado ou indisponível.")
            return

        nome = info.get("name", f"App {app_id}")
        price_overview = info.get("price_overview")
        url_loja = f"https://store.steampowered.com/app/{app_id}/"

        if not price_overview:
            await interaction.followup.send(f"**{nome}** (`{app_id}`): gratuito ou sem preço disponível.\n{url_loja}")
            return

        preco_final = price_overview["final"] / 100
        preco_original = price_overview["initial"] / 100
        desconto = price_overview["discount_percent"]

        if desconto > 0:
            msg = (
                f"**{nome}** (`{app_id}`)\n"
                f"💰 **R$ {preco_final:.2f}** (de ~~R$ {preco_original:.2f}~~ | **-{desconto}%**)\n"
                f"{url_loja}"
            )
        else:
            msg = f"**{nome}** (`{app_id}`)\n💰 **R$ {preco_final:.2f}** (sem desconto)\n{url_loja}"

        await interaction.followup.send(msg)
    except Exception as e:
        await interaction.followup.send(f"Erro ao consultar preço: `{e}`")


@tree.command(name="steam-verificar", description="Executa imediatamente a verificação de promoções")
async def cmd_verificar(interaction: discord.Interaction):
    await interaction.response.defer()
    try:
        alertas = await asyncio.to_thread(executar_verificacao)
        await interaction.followup.send(f"Verificação de preços concluída ({alertas} alerta(s) enviado(s)).")
    except Exception as e:
        await interaction.followup.send(f"Erro ao executar verificação: `{e}`")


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
