<div align="center">

<img src="docs/banner.png" alt="Tgetter: busca em várias fontes de torrent e envio direto para o qBittorrent, pelo celular" width="100%">

<a href="LICENSE"><img alt="Licença MIT" src="https://img.shields.io/badge/licen%C3%A7a-MIT-4ade80"></a>
<img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab?logo=python&logoColor=white">
<img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white">
<img alt="qBittorrent" src="https://img.shields.io/badge/qBittorrent-Web_API-2f67ba?logo=qbittorrent&logoColor=white">

</div>

---

O Tgetter é um app web (PWA) para buscar torrents pelo celular e mandar o resultado
direto para um qBittorrent que roda em outra máquina, como um servidor de casa. A busca
é feita em várias fontes ao mesmo tempo, os resultados repetidos são juntados pelo
infohash e o magnet vai para o qBittorrent com a pasta, a categoria e o nome escolhidos
na hora.

## Motivação

Meu qBittorrent fica num servidor Debian sem monitor. Para baixar alguma coisa eu
precisava abrir o site de busca no celular, copiar o magnet, abrir o WebUI do qBittorrent
e colar, e ainda acertar a pasta de destino. O Tgetter junta essas etapas numa tela só e
resolve dois problemas que apareceram no caminho: resultados duplicados entre sites
diferentes e um HD lento que travava com vários downloads em paralelo.

## Funcionalidades

- **Busca em várias fontes**: Knaben, The Pirate Bay (apibay), YTS, Nyaa e Torrents CSV,
  consultadas em paralelo com `asyncio`. Cada fonte pode ser ligada ou desligada nos
  ajustes, e uma fonte fora do ar não derruba a busca.
- **Deduplicação por infohash**: o mesmo torrent vindo de fontes diferentes vira um item
  só, com o maior número de seeds, as fontes listadas e os trackers de todas somados no
  magnet, além de uma lista de trackers públicos extras.
- **Envio para o qBittorrent**: escolhe pasta (com pastas favoritas), categoria, tags,
  nome do torrent e do conteúdo, layout e se começa pausado. Usa a Web API do
  qBittorrent via [`qbittorrent-api`](https://github.com/rmartin16/qbittorrent-api).
- **Fila**: lista os torrents do qBittorrent com progresso, e permite pausar, retomar e
  apagar (com ou sem os arquivos).
- **Perfil para HD**: ajusta o qBittorrent para disco mecânico (um download ativo por
  vez, download sequencial, pré-alocação, fila de disco maior).
- **Staging em SSD (opcional)**: o download incompleto fica numa pasta no SSD e o
  qBittorrent move para o HD no fim. O Tgetter controla um limite de espaço (10 GB por
  padrão) e manda direto para o HD o que não cabe.
- **Capas**: busca o pôster do título em fontes abertas (YTS, TVmaze, Open Library e
  outras) e guarda um cache local.
- **PWA**: instala na tela inicial do celular, com service worker e aviso quando o
  download termina.

## Prints

<p align="center">
  <img src="docs/busca.jpg" alt="Tela de busca com resultados de ISO do Debian" width="300">
  &nbsp;&nbsp;
  <img src="docs/ajustes.jpg" alt="Tela de ajustes com a conexão do qBittorrent e as preferências de envio" width="300">
</p>

## Instalação

Requisitos: Python 3.10 ou mais novo e um qBittorrent com o WebUI ligado
(*Ferramentas → Opções → Web UI*).

### Rodando local

```bash
git clone https://github.com/iiiiiuri/tgetter.git
cd tgetter
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # ajuste o endereço e o usuário do qBittorrent
python run.py
```

O `run.py` mostra o endereço local e os endereços da rede, para abrir no celular na mesma
Wi‑Fi. Se a porta 8787 estiver ocupada: `TGETTER_PORT=8788 python run.py`.

### Num servidor Linux (systemd)

O `deploy/install.sh` cria o virtualenv, instala as dependências, gera um `.env` e um
`data/settings.json` iniciais e sobe o Tgetter como serviço de usuário do systemd, com
uma entrada no crontab que reinicia o processo se ele cair.

```bash
rsync -avz --exclude .venv --exclude .git --exclude data/settings.json \
  ./ usuario@servidor:~/tgetter/
ssh usuario@servidor '~/tgetter/deploy/install.sh'
```

Para o serviço continuar rodando sem sessão aberta, ative o linger do usuário:
`sudo loginctl enable-linger usuario`.

## Uso

1. Abra `http://<ip-do-servidor>:8787` no celular e, se quiser, use **Instalar** para
   colocar o app na tela inicial.
2. Em **Ajustes**, informe o endereço, o usuário e a senha do WebUI do qBittorrent e
   clique em **Testar**.
3. Busque, filtre por categoria e toque em **Enviar** no resultado. Na folha que abre,
   confira a pasta e o nome e confirme.
4. Acompanhe os downloads na aba **Fila**.

## Configuração

Variáveis de ambiente (lidas do `.env` pelo `start.sh` e pelo `install.sh`):

| Variável | Padrão | Para quê |
| --- | --- | --- |
| `TGETTER_HOST` | `0.0.0.0` | Interface onde o servidor escuta |
| `TGETTER_PORT` | `8787` | Porta do servidor |
| `TGETTER_HOME` | `~/tgetter` | Pasta do projeto usada pelo `start.sh` e pelo `install.sh` |
| `TGETTER_MEDIA_ROOT` | `~/Downloads/torrents` | Raiz das pastas Filmes e Séries criadas pelo `install.sh` |
| `TGETTER_SAVE_ROOT` | vazio | Pasta padrão aplicada ao qBittorrent pelo perfil HD, se ele não tiver uma |
| `QBIT_HOST` | `http://127.0.0.1:8080` | Endereço do WebUI do qBittorrent |
| `QBIT_USERNAME` | `admin` | Usuário do WebUI |
| `QBIT_PASSWORD` | vazio | Senha do WebUI |

O resto fica em `data/settings.json`, que o app cria e atualiza pela tela de ajustes:
pastas favoritas, pasta e categoria padrão, filtros, fontes ligadas, perfil HD e staging
em SSD. As variáveis `QBIT_*` só entram quando o campo correspondente desse arquivo está
vazio; o que foi salvo pela tela vale mais. O arquivo
guarda a senha do qBittorrent em texto puro e está no `.gitignore`. A API nunca devolve
a senha, só um marcador.

> [!NOTE]
> O staging em SSD foi pensado para o qBittorrent em contêiner, onde a pasta temporária
> (`/config/incomplete`, por exemplo) é um caminho dentro do contêiner. Para o Tgetter
> conseguir medir o espaço livre, informe também o caminho da mesma pasta no host.

> [!WARNING]
> O Tgetter não tem autenticação própria. Use só na rede de casa ou atrás de uma VPN
> (Tailscale, WireGuard). Não exponha a porta na internet.

## Stack

- **Backend**: Python 3, FastAPI, Uvicorn, httpx (cliente assíncrono), Pydantic v2,
  `qbittorrent-api`
- **Frontend**: HTML com Jinja2, CSS e JavaScript sem framework, service worker e manifest
  de PWA
- **Deploy**: systemd (serviço de usuário), crontab e shell script

## Aviso

O Tgetter só consulta índices públicos e repassa magnets para o seu qBittorrent. Ele não
hospeda nem distribui conteúdo. O que você baixa é responsabilidade sua: use para
conteúdo que você tem direito de baixar, como distribuições Linux, software livre e obras
em domínio público ou com licença aberta.

## Licença

[MIT](LICENSE)
