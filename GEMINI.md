# Guia do Repositório (`Alertas-Steam`)

> **Regra de manutenção:** Ao realizar uma tarefa, leia e altere **apenas** o módulo responsável pelo domínio afetado. Evite ler ou modificar outros módulos sem necessidade.

## Estrutura de Arquivos

- `bot_comandos.py`: Ponto de entrada principal na raiz. Inicia o servidor HTTP de healthcheck (porta `PORT`) e executa o bot do Discord.
- `jogos.txt`: Lista de jogos/DLCs monitorados no formato `{app_id} = {preco:.2f} # {nome}`.
- `requirements.txt`: Dependências Python do projeto.
- `.github/workflows/vigia.yml`: Workflow manual (`workflow_dispatch`) para execução sob demanda via GitHub Actions.

### `src/steam/`
- `src/steam/parser.py`: Parseamento de `jogos.txt`, extração de AppID de URLs/linhas (`linha.split("#")[0].split("=")[0].strip()`) e formatação/manipulação de linhas.
- `src/steam/api.py`: Consultas à API `appdetails` da Steam (com retry de 30s para HTTP 429), busca automática de nome oficial, extração de validade da promoção e rotina `verificar_precos`.

### `src/discord/`
- `src/discord/webhook.py`: Formatação e envio dos embeds de promoção para `DISCORD_WEBHOOK_URL`.
- `src/discord/commands.py`: Comandos slash (`/steam-lista`, `/steam-adicionar`, `/steam-remover`, `/steam-preco`, `/steam-verificar`) e task agendada diária (`10:05` `America/Los_Angeles`).

### `src/storage/`
- `src/storage/github_sync.py`: Leitura e atualização de `jogos.txt` via API do GitHub.
