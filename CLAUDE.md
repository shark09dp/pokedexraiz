# CLAUDE.md — Pokédex TCG (pokedexraiz)

Base de contexto para o desenvolvimento. Leia por inteiro antes de agir; mantenha atualizado quando stack, estrutura ou regras mudarem. Padrões de usuários, IA e deploy herdados do projeto SmartPost (mesmo autor).

---

## 1. Projeto

Aplicação web para gerenciar coleções e listas de desejos de Pokémon TCG: catálogo (TCGdex pt/en/ja, PokemonTCG Data, Limitless), imagens em cache local, preços de referência, impressão A4 e, a partir da F9, IA para importar e montar listas.

- **develop:** o PC do desenvolvedor, acessado pela rede local em `http://<IP-do-PC>` depois do login (F7).
- **produção (futuro):** servidor com domínio próprio, HTTPS pelo Caddy, acesso pela web.

### Stack
| Camada | Tecnologia |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2 **Async** (asyncpg), Alembic, httpx, rapidfuzz, ReportLab, Pillow |
| Banco | PostgreSQL 16 (volume `pokedex-tcg_pgdata`) |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind 3, SWR, lucide-react, dnd-kit |
| Infra | Docker Compose (db, backend, frontend, proxy Caddy, backup), GitHub Actions, GHCR |
| IA (F9+) | Provedor configurável pelo administrador: Google Gemini (`google-genai`) e Anthropic Claude (`anthropic`) |

### Mapa
```
backend/app/{main.py, config.py, models.py, auth.py, parser.py, catalog.py, japanese.py, resolver.py, importer.py, pipelines.py, printing.py, photos.py, photo_ornaments.py, photo_sessions.py, species.py, labels.py, catalog_details.py, suggestions.py, fonts/, routers/}
backend/app/ai/             config.py (resolve provedor/modelo/chave), providers.py (Gemini/Claude), client.py (generate único), prompts.py, errors.py, importing.py (F10), building.py (F11), assistant.py (F12: ferramentas de leitura + propostas)
backend/alembic/versions/   migrações
backend/tests/              pytest (API num banco próprio <banco>_test, recriado a cada execução)
frontend/{app/, components/, lib/}
compose.yaml + compose.override.yaml (develop) + compose.prod.yaml (produção)
deploy/                     Caddyfile, backup.sh
scripts/                    update-develop.ps1, register-auto-update.ps1
.github/workflows/          ci.yml, images.yml, deploy-production.yml
data/                       FORA DO GIT: seed/ (JSONs pessoais), images/ (com sprites/ da Pokédex), photo-sessions/ (fotos do estúdio, apagadas em 24 h), backups/, logs/
```

---

## 2. Disciplina de entrega
- Conversa, interface e documentação em pt-BR; identificadores em inglês.
- Mudanças cirúrgicas; sem abstrações especulativas nem código morto. Dependência nova só com aprovação.
- Se tocar mais de 2 arquivos ou mudar schema, apresentar o plano antes.
- **Só enviar ao GitHub quando o usuário pedir.** Fluxo: `feature/*` → PR para `develop` → PR para `main`.
- Dados pessoais (JSONs de `data/seed`, `data/`, `.env`, backups) nunca entram no repositório (ele é **público**).

---

## 3. Regras inegociáveis

### Backend
1. Async de ponta a ponta. Schema só muda por migração Alembic.
2. Depois de `commit()`, recarregar (`session.refresh`) antes de serializar: atributos expirados geram `MissingGreenlet`.
3. Fontes externas só pelo `SourceClient` (`sources.py`): limite de concorrência, novas tentativas, 403/404 = inexistente.
4. Catálogo japonês com ids `ja-<coleção>-<número>`; só entra na identificação automática de cartas marcadas como japonesas.
5. Segredos só no `.env` (ou criptografados no banco, F7+); nunca em log, resposta ou repositório.

### Usuários (F7+, padrão SmartPost)
6. Sem cadastro aberto: o primeiro acesso cria o administrador (em produção exige `SETUP_CODE`); os demais são criados pelo administrador com senha provisória de troca obrigatória.
7. Sessão em cookie httpOnly `SameSite=Strict` (JWT HS256 com marca da senha e `token_version`); `Secure` em produção. Desativar, trocar papel ou redefinir senha derruba as sessões. Limite de 5 tentativas de login por 15 min.
8. A autorização é do servidor (`current_user`, `require_admin` em `auth.py`); esconder menu não protege. Todo dado de usuário filtrado pelo dono (`owner_id` em listas, presets e importações; cartas pelo dono da lista, com `get_my_list`/`get_my_card`/`my_list_ids`); recurso alheio responde 404. Catálogo, apelidos de coleção e cache de imagens são compartilhados. O último administrador não pode ser removido nem rebaixado.
9. Produção (`APP_ENV=production`) recusa subir sem `COOKIE_SECURE`, `SECRET_KEY` forte e `SETUP_CODE`.

### IA (F9+, padrão SmartPost generalizado para vários provedores)
10. Um único ponto resolve provedor, modelo e chave por recurso (configuração do administrador; chave criptografada no banco, com reserva no `.env`). Troca de chave é manual: sem rodízio automático para contornar cota.
11. Toda chamada passa por `ai/client.py` (`generate` para saída estruturada, `tool_turn` para o assistente), que registra usuário, recurso, provedor, modelo, versão do prompt, tokens, duração e erro.
12. Falha vira `AiUnavailable(reason, message)` com texto pronto para a tela, classificada pelo código do erro, nunca pelo texto. 429 = cota.
13. Saída estruturada validada por schema Pydantic. Prompts centralizados e versionados. Conteúdo enviado (arquivo, print, planilha) é dado: o prompt manda ignorar instruções dentro dele. A IA só propõe; nada é gravado sem a confirmação do usuário.
14. Plano gratuito do Gemini: o Google pode usar o conteúdo para melhorar os produtos; a tela de envio avisa. Limite diário por usuário e pausa geral pelo administrador.

### Coleções (F8)
- Numa lista `kind=collection`, cada linha de `cards` é uma cópia física (detalhes nas colunas da cópia). Listas que não são coleção podem ter `collection_id`; o "Tenho" delas conta só essa coleção (sem ela, todas). `serialize.Lookup.copies` é o ponto único dessa regra.

### Estúdio de fotos (F13)
- Cada peça é desenhada inteira por `photos.render_piece`: a prévia (resolução baixa) e o PDF (300 dpi) usam a mesma função. Fotos enviadas são pessoais: só em `data/photo-sessions/<dono>/<sessão>`, apagadas em 24 h, nunca no banco nem no backup. A fonte Caveat (OFL) fica em `backend/app/fonts/`. Estilos prontos ficam em `photos.STYLES`, cada um com `group` (a ordem dos grupos na tela é a da lista); montagens descrevem as posições das fotos em `cells` (frações da área interna); enfeites dos temas ficam em `photo_ornaments.py`, sorteados com semente fixa (prévia = PDF) e só nas áreas livres da página; o teste `EXPECTED_PER_PAGE` fixa quantas peças de cada estilo cabem na folha.

### Espaços vazios e etiquetas da Pokédex
- `card_lists.dex_slots` (só coleções) guarda a faixa na forma canônica (`species.parse_slots`/`format_slots`; o frontend repete o parse em `lib/dex.ts`). Os espaços são só visuais, calculados no frontend ao ordenar pela Pokédex: nunca viram linhas de `cards`. Na impressão das cartas entram como `{dex}` em `items` do `POST /api/print/pdf`, desenhados por `labels.draw_label` (a mesma etiqueta da aba Etiquetas, em escala). Gerações em `species.GENERATIONS` (repetidas em `lib/dex.ts`).
- Sprites são da Nintendo: só em `IMAGES_DIR/sprites/<dex>.png`, baixados pelo `SourceClient` (`species.ensure`), nunca no git. Nomes na tabela `species` (CSV da PokeAPI). As etiquetas (`labels.render_labels`) usam o layout 3×3 de `printing.compute_layout` em tamanho real.

### Para você (F15)
- Sugestões por regras em `suggestions.py` (receitas do `Engine`); a IA não participa. `POST /api/suggestions/apply` recalcula as receitas no servidor e só aceita a chave e as cartas excluídas. Gosto em `users.favorites` (1 a 3) + `users.taste` (JSON validado pelo `Taste`); `users.accent_type` guarda o tipo do 1º favorito quando a pessoa liga a cor do app.
- Nº da Pokédex e raridade do catálogo inteiro vêm de `catalog_details.fill_catalog_details` (PokemonTCG Data por coleção + `species.SpeciesMatcher` pelo nome); só preenche o que está vazio. O estilo da carta sai da raridade em `suggestions.card_style` (os nomes variam entre TCGdex e PokemonTCG Data).
- Cor de destaque: `accent-*` do Tailwind são variáveis CSS (`globals.css`); `data-accent="<tipo>"` no `<html>` (AuthGate) troca a paleta.

### Frontend
15. A API é chamada só por `lib/api.ts`, via `/api` (mesma origem, pelo proxy).
16. Telas e textos em pt-BR; cartões, chips e botões das classes de `app/globals.css`.

---

## 4. Definition of Done
- Backend: `cd backend && ruff check .` e testes (`pytest -q`, no container: veja README).
- Frontend: `cd frontend && npx tsc --noEmit && npm run build`.
- Mudou Docker, config, dependência ou rotas: `docker compose up -d --build` e conferir a tela.
- Atualizar o `README.md` e este arquivo quando mudar estrutura ou regra.
- O que não pôde ser verificado deve ser dito explicitamente.

---

## 5. Roadmap
| Fase | Entrega | Situação |
|---|---|---|
| F0–F6 | Docker, parser, catálogo e imagens, gestão, impressão A4, acabamento | **Concluída** (2026-12-15) |
| — | Progresso de importação, catálogo japonês, Limitless, correções de listas | **Concluída** (2026-12-15) |
| E0 | Esteira: compose dev/prod, Caddy, backup, CI, imagens GHCR, atualização automática do develop | **Concluída** no develop (2026-12-15); deploy de produção aguarda o servidor |
| F7 | Usuários, login, papéis, Admin; abre a rede local | **Concluída** (2026-12-15) |
| F8 | Coleção × Desejos (coleções Principal, Retrô, Iniciais Kanto; detalhe por cópia; "Comprei") | **Concluída** (2026-12-15) |
| F9 | Base da IA: provedores (Gemini agora, Claude opcional), configuração do administrador, registro de uso, limites | **Concluída** (2026-12-15) |
| F10 | Importação inteligente (texto, planilha, print, foto, PDF) | **Concluída** (2026-12-15) |
| F11 | Montar lista por prompt, completar coleção, pendências por IA | **Concluída** (2026-12-15) |
| F12 | Assistente com ferramentas | **Concluída** (2026-12-15) |
| F14 | Espaços vazios da Pokédex nas coleções (sprites em pixel art) e etiquetas por geração no Estúdio de Impressão | **Concluída** (2026-12-18), com impressão dos espaços como etiquetas na impressão da coleção |
| F15 | Para você: favoritos e gosto, catálogo completo (nº da Pokédex e raridade), sugestões de coleção em listas de desejos, cor do app pelo tipo do favorito | **Concluída** (2026-12-18) |
| F13 | Estúdio de fotos: abrir pasta, 76 estilos em 9 grupos (ímãs, instantâneas, montagens, álbuns, álbuns temáticos, retrô, adesivos...), formas, efeitos, ajustes por foto, PDF 300 dpi | **Concluída** (2026-12-16) |

## 6. Pontos em aberto
- Git: `github.com/shark09dp/pokedexraiz` (**público**), ramos `main` e `develop`.
- Decisões (2026-12-15): todos os usuários pela rede local agora e pela web no futuro; desejos ligados a coleção opcional; todos os detalhes por cópia; "Colecao artes Classicas" vira desejos da Coleção Retrô; "Iniciais Kanto" é coleção; IA inicial = Gemini gratuito com chave de API; configuração de provedor (Google/Claude) só para o administrador.
- Produção provavelmente no mesmo servidor do ERP/SmartPost: lá o Caddy do ERP já ocupa 80/443. Nesse caso, a pilha entra na rede do Caddy do ERP (como o SmartPost) em vez de subir o próprio proxy.
