import asyncio
import math
import os
from datetime import time as dt_time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord import app_commands
from discord.ext import tasks

from src.steam.api import (
    buscar_fim_promocao,
    buscar_nome_jogo,
    consultar_appdetails,
    verificar_precos,
)
from src.steam.parser import (
    extrair_app_id,
    formatar_linha_jogo,
    jogo_existe,
    listar_linhas_jogos,
    parsear_jogos,
    remover_jogo,
)
from src.storage.github_sync import ler_jogos_github, salvar_jogos_github

try:
    FUSO_STEAM = ZoneInfo("America/Los_Angeles")
except ZoneInfoNotFoundError:
    FUSO_STEAM = timezone(timedelta(hours=-8))
HORARIO_ATUALIZACAO_STEAM = dt_time(hour=10, minute=5, tzinfo=FUSO_STEAM)
ITENS_POR_PAGINA = 12
COR_STEAM = 0x66C0F4
COR_SUCESSO = 0x2ECC71
COR_REMOCAO = 0xE67E22
COR_ERRO = 0xE74C3C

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


def _formatar_preco_alvo(preco_alvo: float) -> str:
    if preco_alvo >= 999:
        return "Qualquer promoção"
    return f"até R$ {preco_alvo:.2f}"


def _parsear_item_lista(linha: str) -> str:
    parte_dados, _, comentario = linha.partition("#")
    if "=" in parte_dados:
        app_id_raw, preco_raw = parte_dados.split("=", 1)
        app_id = app_id_raw.strip()
        try:
            preco_alvo = float(preco_raw.strip().replace(",", "."))
        except ValueError:
            preco_alvo = 999.00
    else:
        app_id = parte_dados.strip()
        preco_alvo = 999.00

    nome = comentario.strip() or f"App {app_id}"
    texto_alvo = _formatar_preco_alvo(preco_alvo)
    return f"• **[{nome}](https://store.steampowered.com/app/{app_id}/)** (`{app_id}`) — Alvo: **{texto_alvo}**"


def _criar_embed_erro(titulo: str, descricao: str) -> discord.Embed:
    return discord.Embed(title=titulo, description=descricao, color=COR_ERRO)


class ListaPaginadaView(discord.ui.View):
    def __init__(self, itens: list[str]):
        super().__init__(timeout=120)
        self.itens = itens
        self.pagina = 0
        self.total_paginas = max(1, math.ceil(len(itens) / ITENS_POR_PAGINA))
        self._atualizar_botoes()

    def _atualizar_botoes(self):
        self.btn_anterior.disabled = self.pagina <= 0
        self.btn_proximo.disabled = self.pagina >= self.total_paginas - 1

    def criar_embed(self) -> discord.Embed:
        inicio = self.pagina * ITENS_POR_PAGINA
        fim = inicio + ITENS_POR_PAGINA
        fatia = self.itens[inicio:fim]

        embed = discord.Embed(
            title=f"🎮 Jogos Monitorados ({len(self.itens)})",
            description="\n".join(fatia) if fatia else "Nenhum jogo cadastrado.",
            color=COR_STEAM,
        )
        if self.total_paginas > 1:
            embed.set_footer(text=f"Página {self.pagina + 1} de {self.total_paginas}")
        return embed

    @discord.ui.button(label="⬅️ Anterior", style=discord.ButtonStyle.secondary)
    async def btn_anterior(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.pagina = max(0, self.pagina - 1)
        self._atualizar_botoes()
        await interaction.response.edit_message(embed=self.criar_embed(), view=self)

    @discord.ui.button(label="Próximo ➡️", style=discord.ButtonStyle.secondary)
    async def btn_proximo(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.pagina = min(self.total_paginas - 1, self.pagina + 1)
        self._atualizar_botoes()
        await interaction.response.edit_message(embed=self.criar_embed(), view=self)


@tree.command(name="steam-lista", description="Mostra os jogos monitorados no jogos.txt")
async def cmd_lista(interaction: discord.Interaction):
    await interaction.response.defer()
    try:
        conteudo, _ = await asyncio.to_thread(ler_jogos_github)
        linhas = listar_linhas_jogos(conteudo)
        itens = [_parsear_item_lista(linha) for linha in linhas]

        if len(itens) > ITENS_POR_PAGINA:
            view = ListaPaginadaView(itens)
            await interaction.followup.send(embed=view.criar_embed(), view=view)
        else:
            embed = discord.Embed(
                title=f"🎮 Jogos Monitorados ({len(itens)})",
                description="\n".join(itens) if itens else "Nenhum jogo cadastrado.",
                color=COR_STEAM,
            )
            await interaction.followup.send(embed=embed)
    except Exception as e:
        await interaction.followup.send(embed=_criar_embed_erro("Erro ao ler lista", f"`{e}`"))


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
        await interaction.followup.send(
            embed=_criar_embed_erro("Entrada inválida", "Envie um ID numérico válido ou link da loja Steam.")
        )
        return
    try:
        conteudo, sha = await asyncio.to_thread(ler_jogos_github)
        linhas = conteudo.splitlines()
        if jogo_existe(linhas, app_id):
            await interaction.followup.send(
                embed=_criar_embed_erro("Jogo já monitorado", f"O ID `{app_id}` já está na lista.")
            )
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

        embed = discord.Embed(
            title="✅ Jogo adicionado ao monitoramento",
            url=f"https://store.steampowered.com/app/{app_id}/",
            color=COR_SUCESSO,
        )
        embed.add_field(name="🎮 Jogo", value=nome_final or f"App {app_id}", inline=True)
        embed.add_field(name="🆔 AppID", value=f"`{app_id}`", inline=True)
        embed.add_field(name="🎯 Preço-alvo", value=_formatar_preco_alvo(preco_alvo), inline=True)
        await interaction.followup.send(embed=embed)
    except Exception as e:
        await interaction.followup.send(embed=_criar_embed_erro("Erro ao salvar no GitHub", f"`{e}`"))


@tree.command(name="steam-remover", description="Remove um jogo pelo ID ou link da Steam")
@app_commands.describe(jogo="Link da Steam ou AppID para remover")
async def cmd_remover(interaction: discord.Interaction, jogo: str):
    await interaction.response.defer()
    app_id = extrair_app_id(jogo)
    if not app_id:
        await interaction.followup.send(
            embed=_criar_embed_erro("Entrada inválida", "Envie um ID numérico válido ou link da loja Steam.")
        )
        return
    try:
        conteudo, sha = await asyncio.to_thread(ler_jogos_github)
        linhas = conteudo.splitlines()
        novas = remover_jogo(linhas, app_id)
        if len(novas) == len(linhas):
            await interaction.followup.send(
                embed=_criar_embed_erro("Não encontrado", f"ID `{app_id}` não encontrado na lista.")
            )
            return

        nome_removido = f"App {app_id}"
        for linha in linhas:
            if linha not in novas and "#" in linha:
                comentario = linha.split("#", 1)[1].strip()
                if comentario:
                    nome_removido = comentario
                break

        await asyncio.to_thread(
            salvar_jogos_github,
            "\n".join(novas) + "\n",
            sha,
            f"Remove {app_id} via Discord",
        )

        embed = discord.Embed(
            title="🗑️ Jogo removido do monitoramento",
            color=COR_REMOCAO,
        )
        embed.add_field(name="🎮 Jogo", value=nome_removido, inline=True)
        embed.add_field(name="🆔 AppID", value=f"`{app_id}`", inline=True)
        await interaction.followup.send(embed=embed)
    except Exception as e:
        await interaction.followup.send(embed=_criar_embed_erro("Erro ao atualizar no GitHub", f"`{e}`"))


@tree.command(name="steam-preco", description="Consulta o preço atual de um jogo na Steam")
@app_commands.describe(jogo="Link da Steam ou AppID (ex: 1174180)")
async def cmd_preco(interaction: discord.Interaction, jogo: str):
    await interaction.response.defer()
    app_id = extrair_app_id(jogo)
    if not app_id:
        await interaction.followup.send(
            embed=_criar_embed_erro("Entrada inválida", "Envie um ID numérico válido ou link da loja Steam.")
        )
        return
    try:
        info = await asyncio.to_thread(consultar_appdetails, app_id)
        if not info:
            await interaction.followup.send(
                embed=_criar_embed_erro("Não encontrado", f"AppID `{app_id}` não encontrado ou indisponível.")
            )
            return

        nome = info.get("name", f"App {app_id}")
        price_overview = info.get("price_overview")
        url_loja = f"https://store.steampowered.com/app/{app_id}/"

        if not price_overview:
            embed = discord.Embed(
                title=f"🎮 {nome}",
                url=url_loja,
                description="Gratuito ou sem preço disponível.",
                color=COR_STEAM,
            )
            embed.add_field(name="🆔 AppID", value=f"`{app_id}`", inline=True)
            await interaction.followup.send(embed=embed)
            return

        preco_final = price_overview["final"] / 100
        preco_original = price_overview["initial"] / 100
        desconto = price_overview["discount_percent"]

        embed = discord.Embed(
            title=f"🎮 {nome}",
            url=url_loja,
            color=COR_SUCESSO if desconto > 0 else COR_STEAM,
        )
        embed.add_field(name="🆔 AppID", value=f"`{app_id}`", inline=True)
        embed.add_field(name="💰 Preço Atual", value=f"**R$ {preco_final:.2f}**", inline=True)
        if desconto > 0:
            embed.add_field(name="🏷️ Preço Original", value=f"~~R$ {preco_original:.2f}~~", inline=True)
            embed.add_field(name="🔥 Desconto", value=f"**-{desconto}%**", inline=True)
        await interaction.followup.send(embed=embed)
    except Exception as e:
        await interaction.followup.send(embed=_criar_embed_erro("Erro ao consultar preço", f"`{e}`"))


@tree.command(name="steam-checar", description="Verifica detalhes, preço e validade de oferta de um jogo na Steam")
@app_commands.describe(jogo="Link da Steam ou AppID (ex: 1174180)")
async def cmd_checar(interaction: discord.Interaction, jogo: str):
    await interaction.response.defer()
    app_id = extrair_app_id(jogo)
    if not app_id:
        await interaction.followup.send(
            embed=_criar_embed_erro("Entrada inválida", "Envie um ID numérico válido ou link da loja Steam.")
        )
        return
    try:
        info, (validade_texto, _) = await asyncio.gather(
            asyncio.to_thread(consultar_appdetails, app_id),
            asyncio.to_thread(buscar_fim_promocao, app_id),
        )
        if not info:
            await interaction.followup.send(
                embed=_criar_embed_erro("Não encontrado", f"AppID `{app_id}` não encontrado ou indisponível.")
            )
            return

        nome = info.get("name", f"App {app_id}")
        imagem = info.get("header_image", "")
        price_overview = info.get("price_overview")
        url_loja = f"https://store.steampowered.com/app/{app_id}/"

        if not price_overview:
            embed = discord.Embed(
                title=f"🔎 {nome}",
                url=url_loja,
                description="Gratuito ou sem preço disponível na loja.",
                color=COR_STEAM,
            )
            if imagem:
                embed.set_image(url=imagem)
            await interaction.followup.send(embed=embed)
            return

        preco_final = price_overview["final"] / 100
        preco_original = price_overview["initial"] / 100
        desconto = price_overview["discount_percent"]

        embed = discord.Embed(
            title=f"🔎 {nome}",
            url=url_loja,
            color=COR_SUCESSO if desconto > 0 else COR_STEAM,
        )
        if imagem:
            embed.set_image(url=imagem)

        embed.add_field(name="💰 Preço Atual", value=f"**R$ {preco_final:.2f}**", inline=True)
        if desconto > 0:
            embed.add_field(name="🏷️ Preço Original", value=f"~~R$ {preco_original:.2f}~~", inline=True)
            embed.add_field(name="🔥 Desconto", value=f"**-{desconto}%**", inline=True)
            embed.add_field(name="⏳ Validade da Promoção", value=validade_texto, inline=False)
        else:
            embed.add_field(name="🔥 Desconto", value="Sem promoção ativa", inline=True)

        await interaction.followup.send(embed=embed)
    except Exception as e:
        await interaction.followup.send(embed=_criar_embed_erro("Erro ao checar jogo", f"`{e}`"))


@tree.command(name="steam-verificar", description="Executa imediatamente a verificação de promoções")
async def cmd_verificar(interaction: discord.Interaction):
    await interaction.response.defer()
    try:
        resumo = await asyncio.to_thread(executar_verificacao)
        await interaction.followup.send(
            f"**Verificação concluída:**\n"
            f"• Jogos verificados: **{resumo['verificados']}**\n"
            f"• Em promoção dentro do alvo: **{resumo['em_promocao']}**\n"
            f"• Alertas novos enviados: **{resumo['alertas_enviados']}**"
        )
    except Exception as e:
        await interaction.followup.send(embed=_criar_embed_erro("Erro ao executar verificação", f"`{e}`"))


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
