# Pokédex TCG — gerenciador local da coleção

Sistema web pessoal, 100% local em Docker, para gerenciar listas de cartas Pokémon TCG: coleção, desejos, preços de referência, imagens em alta resolução em cache e impressão de proxies/fichas em A4.

## Como usar

```bash
cp .env.example .env      # uma vez; ajuste se quiser
docker compose up -d --build
```

- App: **http://localhost** (porta de entrada única, pelo proxy Caddy). Também em http://localhost:3010 (só neste PC).
- API (Swagger): http://localhost:8010/docs (só neste PC)

Na primeira subida o backend, sozinho:

1. sincroniza o catálogo (TCGdex em pt/en/ja + PokemonTCG Data), cerca de 1 a 2 minutos;
2. importa os `*.json` de `data/seed/` (seus JSONs pessoais; ficam fora do git) como listas;
3. identifica as cartas e baixa as imagens em alta resolução para `data/images/`.

O andamento aparece no rodapé do menu lateral. Depois disso, listas, fichário, tabela e impressão funcionam offline.

**Primeiro acesso:** a tela de login pede nome, e-mail e senha e cria a conta de **administrador**, que fica com as listas que já estavam no sistema. Não há cadastro aberto: os demais usuários são criados pelo administrador em **Admin**, com uma senha provisória que a pessoa troca no primeiro login. Cada usuário vê só as próprias listas; o catálogo e o cache de imagens são compartilhados. Em produção, o primeiro acesso exige o `SETUP_CODE` do `.env`.

Configuração por `.env` (veja `.env.example`): `BIND_ADDR` (127.0.0.1 = só este PC; 0.0.0.0 = rede local), `HTTP_PORT` (80), `APP_PORT` (3010), `BACKEND_PORT` (8010), `SEED_DIR` (`./data/seed`), `IMAGE_TAG`, `SECRET_KEY` (assina as sessões), `SETUP_CODE`, `COOKIE_SECURE`, `SESSION_HOURS` e, como reserva da IA, `GEMINI_API_KEY` / `ANTHROPIC_API_KEY`.

## Ambientes e deploy

| Ambiente | Branch | Como roda | Endereço |
|---|---|---|---|
| Local (desenvolvimento) | qualquer | `IMAGE_TAG=local docker compose up -d --build` | http://localhost |
| **develop** | `develop` | Imagens `:develop` do GitHub Container Registry, atualizadas sozinhas neste PC | http://&lt;IP-deste-PC&gt; (rede local, após o login da F7) |
| **produção** | `main` | `docker compose -f compose.yaml -f compose.prod.yaml up -d` num servidor, HTTPS automático | `SITE_ADDRESS` do `.env` |

**Esteira (GitHub Actions):**

- `ci.yml`: em todo PR e push em `develop`/`main`: lint (ruff), migrações num banco vazio, testes do backend; tipos e build do frontend.
- `images.yml`: em push em `develop`/`main` e em tags `vX.Y.Z`: publica `ghcr.io/shark09dp/pokedexraiz/{backend,frontend}` com as tags da branch, do commit e da versão.
- `deploy-production.yml`: manual, protegido pelo ambiente `production` (aprovação), atualiza o servidor por SSH.

Fluxo: `feature/*` → PR para `develop` (deploy automático na rede local) → PR para `main` (produção, com aprovação).

**Atualização automática do develop neste PC:** `powershell -ExecutionPolicy Bypass -File scripts\register-auto-update.ps1` registra a tarefa `PokedexRaiz-AutoUpdate` (a cada 5 min; log em `data/logs/auto-update.log`). Para pausar enquanto testa uma build local, crie `data/.no-auto-update`. Para remover: `Unregister-ScheduledTask -TaskName 'PokedexRaiz-AutoUpdate'`.

**Backup:** o serviço `backup` grava um dump diário do banco em `data/backups/` (14 dias). As imagens ficam em `data/images/` (copie a pasta junto). Restaurar:

```bash
docker compose exec -T backup sh -c "dropdb --if-exists pokedex_restaurado; createdb pokedex_restaurado && pg_restore -d pokedex_restaurado --no-owner /backups/<arquivo>.dump"
```

**Produção (preparada, ainda sem servidor):** `.env` com `SITE_ADDRESS=seu.dominio.com`, `PUBLIC_URL=https://seu.dominio.com`, `SECRET_KEY` e `POSTGRES_PASSWORD` fortes; DNS apontando para o servidor; portas 80/443 abertas. No GitHub: ambiente `production` com revisores, segredo `PROD_SSH_KEY` e variáveis `PROD_SSH_HOST`, `PROD_SSH_USER`, `PROD_PATH`.

## Telas

| Tela | Para quê |
|---|---|
| **Para você** | Escolha de 1 a 3 Pokémon favoritos e o seu gosto (gerações, tipos, estilo de carta, japonesas, era, orçamento, tamanho, lendários). O app sugere coleções a partir do catálogo: o favorito no seu estilo, a linha evolutiva, o seu time, as japonesas, através das eras, o time do tipo e a Pokédex da geração (só os Pokémon que faltam nas suas coleções). Veja as cartas, tire as que não quiser e transforme uma ou várias sugestões em listas de desejos ligadas a uma coleção. Opcional: a cor do app segue o tipo do favorito principal, e os sprites dos favoritos aparecem no menu |
| **Minhas Listas** | Visão geral, com progresso "Tenho X/Y" e o valor que falta comprar |
| **Lista** | Fichário (3×3 ou 4×3, páginas espelhadas, ←/→) ou Tabela (edição inline, seleção em lote). Ordenar por (nas duas visões, lembrado por lista): ordem da lista, nº da Pokédex, nome, coleção, nº na coleção, raridade, tenho/falta, data de aquisição e preços; "Aplicar como ordem" grava a ordenação como ordem manual. Arrastar e soltar reordena. Filtros: Tenho / Falta / Para imprimir / A conferir, coleção, variante, faixa da Pokédex e faixa de preço. **Espaços vazios** (coleções com faixa da Pokédex): ordenando por nº da Pokédex, cada número sem carta aparece no lugar certo com o sprite em pixel art, o número e o nome; clicar abre o Explorador já buscando o Pokémon. O cabeçalho mostra "Pokédex X de Y" |
| **Painel da carta** | Tenho/Falta, **Comprei**, imprimir, preços mín/médio/máx, preço pago, preços online (Cardmarket €, TCGplayer US$), detalhes da cópia (nas coleções), "tenho hoje", notas, trocar arte, enviar imagem ou URL, copiar ou mover entre listas. Atalhos `T`, `P`, `J`/`K` |
| **Pendências** | Cartas que o sistema não identificou sozinho, com sugestões numeradas (`1`–`6`, `Enter`), mapeamento de setIds desconhecidos e "Marcar conferida". **Sugerir com IA** compara até 25 cartas com as sugestões e indica a mais provável; você aceita uma a uma |
| **Montar com IA** | Descreva a lista ("todas as IR da 151", "Eevee e evoluções japonesas") e a IA busca as cartas no catálogo local; em **Completar coleção**, mostra só o que a coleção escolhida ainda não tem e cria uma lista de desejos ligada a ela. Você marca o que entra antes de criar |
| **Assistente** | Pergunte sobre suas listas e o catálogo ("quais Charizard eu tenho?", "quanto falta na lista X?"). Ele consulta com ferramentas e, para adicionar cartas ou criar listas, **propõe**: nada muda até você clicar em Confirmar |
| **Explorador** | Busca no catálogo local (nome, `#106`, `094/202`, coleção) e "Adicionar à lista" |
| **Estúdio de Impressão** | A4 com 4/6/8/9/12/16 cartas. O 3×3 sai no **tamanho real 63×88 mm**. Espaçamento, margem, marcas de corte, linha tracejada, rodapé e presets. Ctrl+P ou **PDF** (ReportLab). Numa coleção com espaços vazios, ordenada pela Pokédex, o **Imprimir lista** leva os espaços como etiquetas (sprite, número e nome) no lugar de cada Pokémon que falta, como no fichário; dá para desligar na própria tela |
| **Estúdio de Impressão → Etiquetas** | Etiquetas da Pokédex em tamanho de carta (63×88 mm, 9 por A4) para marcar no fichário o lugar das cartas: sprite em pixel art, número, nome e geração. Escolha as gerações (1ª a 9ª) e, se quiser, só os números que faltam numa coleção. Marcas de corte e linha tracejada. |
| **Estúdio de Impressão → Fotos** | Abra uma pasta do computador (ou arraste) e imprima qualquer foto em A4 ou gere PDF em 300 dpi. 76 estilos prontos em 9 grupos: **Ímãs de geladeira** (quadrado, retangular, mini, grande, redondo, coração, hexágono, moldura colorida, moldura clássica, mini Polaroid, com legenda, selo postal, 4 fotos), **Instantâneas** (Polaroid, Polaroid com fita, Instax Mini, Square e Wide), **Montagens** (10×15 com 2 ou 4 fotos, destaque + 3, tira de filme, cabine de fotos, folha A4 com 9 fotos, destaque + 4, mosaico, com título e mural de Polaroids), **Álbuns** (páginas A4 clássica com cantoneiras, página preta, scrapbook kraft com fita, moderno, viagem, bebê, círculos e revista; A4 deitado com panorama ou galeria escura; quadrado 20×20 com 4, 9 ou destaque; quadrado 14×14 e meia folha 14×20, duas por folha), **Álbuns temáticos** (formatura, casamento, alianças, aniversário, aniversário infantil, 15 anos, chá de bebê/batizado, Natal, Ano Novo, Dia das Mães, Dia dos Pais, Dia dos Namorados, festa junina, Páscoa e pet, com enfeites desenhados: capelos, alianças, balões, confete, bandeirinhas, corações, estrelas, flores, flocos de neve, ovinhos e patinhas), **Retrô e efeitos**, **Adesivos** (redondo, oval, coração, estrela, com contorno), **Revelação e documentos** (10×15, 13×18, 3×4) e **Cartas e papelaria** (Carta TCG, postal, marcador, folha de contato). Nas montagens e álbuns, as fotos entram na ordem da lista; dá para trocar o título da página, a estampa do fundo e ligar cantoneiras, fita, sombra e legenda em cada foto. A linha de corte acompanha a forma da peça. Efeitos (P&B, sépia, vintage, anos 70, lomo...), granulado, vinheta, moldura, legenda manuscrita, enquadramento por arrasto, zoom, giro, cópias e "meus estilos". Com mais de 12 fotos, a grade de miniaturas começa recolhida (clique na contagem para abrir; aberta, rola dentro do painel). Aceita JPG, PNG, WEBP e HEIC |
| **Importar & Dados** | Importar JSON com preview; **Importar com IA**: cole uma lista em qualquer formato ou envie planilha (CSV/XLSX), print, foto ou PDF, e confira o resultado antes de importar; baixar imagens, backup e restauração das suas listas. O administrador também reimporta a pasta seed e sincroniza catálogo e preços |
| **Minha conta** | Trocar a senha (encerra as outras sessões) e sair |
| **Admin** | Só administradores: criar usuários (senha provisória exibida uma vez), mudar papel, desativar, gerar nova senha provisória, encerrar sessões e excluir contas. O último administrador ativo não pode ser rebaixado nem removido. Aba **IA**: chaves (Gemini/Claude), provedor e modelo por recurso, limite diário, pausa geral. Aba **Uso**: chamadas, erros e tokens por usuário, recurso e modelo |

`Ctrl+K` abre a paleta de comandos (navegação e busca em todas as listas).

## Regras importantes

- **IA:** o administrador escolhe, por recurso, o provedor (Google Gemini ou Anthropic Claude), o modelo e a chave. As chaves ficam **criptografadas no banco** (derivadas do `SECRET_KEY`: se ele mudar, cadastre as chaves de novo) e nunca voltam pela API; sem chave cadastrada, vale a do `.env`. Não há troca automática de chave. Toda chamada fica registrada (usuário, recurso, modelo, versão do prompt, tokens, duração, erro). Cada usuário tem um limite diário (geral ou próprio). A IA só propõe: nada é gravado sem você confirmar. **Plano gratuito do Gemini:** o Google pode usar o conteúdo enviado para melhorar os produtos dele; as telas de envio avisam.

- **Coleções e desejos:** você pode ter várias listas do tipo *Coleção* (por exemplo Principal, Retrô, Iniciais Kanto). Cada carta de uma coleção é **uma cópia física**, com estado (NM a DMG), idioma, acabamento, graduação, data e local da compra e preço pago; "Mais uma cópia" duplica a linha. Uma lista de desejos pode ser **ligada a uma coleção** (Editar lista → Coleção ligada).
- **"Tenho"** numa lista de desejos ligada conta só a coleção ligada; sem ligação, conta qualquer coleção sua. O painel da carta mostra quantas cópias você tem.
- **"Comprei"** (no painel de uma carta de desejos) registra a compra: uma cópia nova entra na coleção ligada (ou na que você escolher) com preço, data, local, estado e idioma, e o desejo fica como conquistado. Marcar "Tenho" sem detalhes continua funcionando como antes.
- **Imagens:** primeiro TCGdex PT (`high.png`), depois TCGdex EN/JA, depois PokemonTCG Data (`_hires.png`) e por fim Limitless TCG (promos MEP/SVP e coleções japonesas); se nada existir, você envia a imagem.
- **Cartas japonesas:** o catálogo japonês do TCGdex entra com ids `ja-<coleção>-<número>` (ex.: `ja-M6a-114`) e nomes traduzidos para inglês pela tabela de espécies da PokeAPI. Ele só é usado na identificação automática de cartas marcadas como japonesas ("japonesa", "jp" ou um apelido terminado em `-ja`); no seletor de arte e no Explorador aparecem com o selo JP.
- **Para você** usa regras, não IA: as cartas saem do catálogo local, e aplicar uma sugestão recalcula tudo no servidor. Para funcionar bem, o catálogo precisa do nº da Pokédex e da raridade de cada carta: a tarefa **Completar dados do catálogo** (Importar & Dados, administrador; roda também ao sincronizar) preenche isso pelo PokemonTCG Data e, no que faltar, pelo nome da carta. Salvar o gosto prepara os dados dos favoritos em segundo plano (raridade e preço, sem baixar imagens grandes). O orçamento usa o preço médio do Cardmarket (€); cartas sem preço não são descartadas.
- **Espaços vazios da Pokédex:** em "Editar lista" de uma coleção, escolha a faixa (Kanto, Johto, …, Nacional ou personalizada, como `1-9, 25`). Os espaços não são cartas: não entram em contagens, preços, "Tenho" nem backup. Na impressão da coleção pela ordem da Pokédex, saem como etiquetas no lugar das cartas que faltam.
- **Sprites da Pokédex** (pixel art 96×96 do repositório PokeAPI/sprites) ficam em `data/images/sprites/<nº>.png`, fora do git e do backup (dá para baixar de novo). Ligar a faixa numa coleção baixa os dela; **Importar & Dados → Baixar todos os sprites** baixa os 1025 (cerca de 2 MB); o PDF das etiquetas baixa o que faltar. Os nomes ficam na tabela `species`.
- **Fotos do estúdio** ficam em `data/photo-sessions/`, separadas por usuário, e são apagadas sozinhas em 24 horas (ou ao fechar a sessão). Não entram no banco nem no backup.
- **Preços online** ficam em EUR/USD, sem conversão. Os seus preços em R$ nunca são sobrescritos.
- **Segurança da identificação:** se o `dexId` oficial da carta não bater com o `#NNN` do seu nome, a carta volta para Pendências em vez de ficar errada.
- **Reimportar** um JSON alterado só *acrescenta* as cartas novas; suas edições continuam como estão.
- Impressão: na janela da impressora, use **tamanho real / 100%**, não "ajustar à página".

## Estrutura

```
compose.yaml         db (Postgres 16) · backend (FastAPI) · frontend (Next.js) · proxy (Caddy) · backup
compose.override.yaml / compose.prod.yaml   develop (rede local) / produção (domínio + HTTPS)
deploy/              Caddyfile · backup.sh
scripts/             atualização automática do develop (Windows)
.github/workflows/   CI, imagens (GHCR) e deploy de produção
backend/app/         parser.py (formato do nome) · catalog.py (sincronização + apelidos de coleção)
                     resolver.py (carta → catálogo → imagem) · printing.py (layout A4 + PDF)
                     species.py (Pokédex: nomes, gerações, tipos, evolução, faixas, sprites) · labels.py (PDF das etiquetas)
                     catalog_details.py (nº da Pokédex e raridade do catálogo inteiro) · suggestions.py (gosto e receitas do Para você)
                     photos.py + photo_ornaments.py + photo_sessions.py (estúdio de fotos: estilos, efeitos, enfeites dos temas, PDF, sessões de 24 h)
                     ai/ (provedores, configuração, prompts, chamada única) · routers/ (API REST) · alembic/ (migrações)
backend/tests/       testes do parser, incluindo todos os nomes reais de data/seed (pulado no CI, onde a pasta não existe)
frontend/            app/ (telas) · components/ · lib/
data/                fora do git: seed/ (seus JSONs) · images/ (cache sha256 + print/) · photo-sessions/ (fotos do estúdio, 24 h) · backups/ · logs/
```

Testes: `docker compose run --rm -v ./backend/tests:/app/tests -v ./data/seed:/seed:ro backend sh -c "pip install -q pytest && pytest -q tests"` · Lint: `cd backend && ruff check .`

Os testes de API usam um banco próprio, `pokedex_test`, recriado a cada execução no mesmo PostgreSQL: os dados reais não são tocados. Sem PostgreSQL acessível, eles são pulados.

Mapeamento de setIds: os apelidos especiais (`sittg`, `czgg`, `artg`, `lortg`, `tr`, `ex1`, `g1`…) estão em `backend/app/catalog.py` (`SEED_ALIASES`). Os outros resolvem automaticamente pelo código oficial da coleção. Você também pode mapear pela tela **Pendências**.
