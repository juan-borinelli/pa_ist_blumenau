# CLAUDE.md · Motor de Conformidade IST Blumenau

Instruções para o Claude Code (e qualquer pessoa) trabalhando neste repositório. Leia antes de qualquer tarefa.

## O que é

Webapp em **Streamlit** + **Supabase** (Postgres, Auth, RLS) para o Instituto SENAI de Tecnologia Ambiental de Blumenau (IST). Projeto acadêmico (UniSENAI, Projeto Aplicado I, CDIA 2026/2) com chance de virar produto.

Objetivo: funcionários do IST enviam a planilha de resultados exportada do UltraLIMS; a pipeline valida, normaliza, compara com as legislações cadastradas e devolve avaliação de conformidade, parecer sugerido, alertas de desvio e relatório para download. O fluxo de laboratório (proposta, coleta, recebimento, lançamento) continua no UltraLIMS.

## Documentos (fonte da verdade, nesta ordem)

1. `docs/02-casos-de-uso.md` · 14 casos de uso, 3 cargos com herança, automações A1–A10
2. `docs/03-modelo-de-dados.md` · modelo v2 e regras garantidas pelo banco
3. `docs/04-pipeline.md` · layouts, os 16 formatos de valor, os 3 problemas, avaliação, parecer, alerta
4. `docs/05-seguranca.md` · regras obrigatórias de segurança e LGPD
5. `docs/06-decisoes.md` · decisões tomadas e perguntas em aberto para o IST
6. `docs/01-visao-e-escopo.md` · contexto e o que está fora do escopo

Se uma tarefa contradiz esses documentos, pare e pergunte. Se uma decisão nova for tomada, registre em `docs/06-decisoes.md`.

## Cargos (hierarquia)

Gerente técnico / Administrador (3) > Coordenador de relatórios (2) > Técnico de laboratório (1). Cargo maior herda tudo do menor. O código pergunta por **permissão** (`relatorio.aprovar`), nunca por cargo. Lista de permissões em `supabase/seed.sql`.

## Estrutura esperada

```text
main.py                 # entrada do Streamlit: st.navigation montado a partir das permissões
login.py                # login, sessão, exigir_permissao() (módulo importado, não é página)
pages/                  # uma página por caso de uso (home.py já existe)
repositorio/            # acesso ao Supabase (supabase-py com o token do usuário)
pipeline/               # regras de negócio puras: SEM import streamlit, SEM acesso a banco
back_pipe.py            # protótipo inicial; será substituído por pipeline/ e pode ser removido
tests/                  # pytest da pipeline (fixtures ANONIMIZADAS)
supabase/
  migrations/           # schema versionado; nunca alterar o banco à mão
  seed.sql              # dados de referência
  seed_demo.sql         # dados fictícios (só desenvolvimento)
  tests/                # testes SQL de RLS e fluxo
docs/
```

## Comandos

```bash
uv sync
uv run pytest                            # testes da pipeline
uv run streamlit run main.py             # app local (precisa de .streamlit/secrets.toml)
supabase db push                         # aplica migrations no projeto linkado
PGHOST=... ./supabase/tests/rodar_local.sh   # testes SQL num Postgres local
```

## Regras obrigatórias

**Segurança**
- Cliente Supabase **por sessão** em `st.session_state`, com a chave **publishable** e o login do usuário. Nunca em `st.cache_resource`.
- A chave **secret/service_role** nunca entra no app Streamlit. Só em scripts de manutenção fora do app.
- Toda página chama `exigir_permissao("<codigo>")` na primeira linha; toda função que grava confere de novo.
- `st.cache_data` só para catálogos iguais para todos (legislações, ensaios, unidades), com `ttl`. Nada que dependa do usuário.
- Nada de `unsafe_allow_html`, `st.html` ou `components.html` com texto vindo de dados. Se inevitável, `html.escape()`.
- Erros: logar no servidor com id de correlação; mostrar ao usuário só o id. Nunca `st.write(e)` nem `st.exception`.
- Upload: validar tamanho (10 MB), assinatura ZIP, tamanho descompactado e macro (`vbaProject.bin`) antes de abrir. `defusedxml` instalado. Nunca `pickle`, `joblib`, `eval`.
- Exportação: prefixar `'` em texto que comece com `= + - @ \t \r`.
- PostgREST: nunca montar `.or_()` ou `.filter()` com texto digitado. Usar `.eq()`, `.ilike()` etc.

**Banco**
- Mudança de schema só por migration nova em `supabase/migrations/` (nunca editar uma já aplicada).
- Toda tabela nova: `enable` + `force row level security` e políticas de select/insert/update na mesma migration. O teste `10_fluxo_e_permissoes.sql` verifica.
- Toda função nova: `revoke execute ... from anon, public` e `grant` só a quem precisa.
- Critério regulatório já usado não é editado: encerra a vigência e cria outro.

**Pipeline**
- `Decimal` do início ao fim, nunca `float` na comparação.
- Ensaio identificado sempre pelo código, nunca pelo nome.
- Nada é descartado em silêncio: o que não for interpretado vira pendência.
- Cada formato de valor e cada caso de fronteira tem teste.

**Dados e LGPD**
- Nunca commitar planilha, dump ou export com dado real do IST. Fixtures são anonimizadas.
- Logs sem senha, token, e-mail ou conteúdo de arquivo; usar o UUID do usuário.
- O arquivo importado não é guardado (só o hash).

## Estilo

- Código, nomes de tabela e mensagens em **português**; identificadores sem acento.
- Python 3.11 (`.python-version`), `ruff` para lint e formatação, type hints nas funções públicas da pipeline.
- Segredos lidos por `st.secrets` (`.streamlit/secrets.toml` local, gerenciador de secrets no Community Cloud). O `.env` fica só para scripts fora do Streamlit.
- Dependências por `uv add` / `uv remove` (nunca editar o `uv.lock` à mão).
- Interface em pt-BR: datas `dd/mm/aaaa`, vírgula decimal na exibição, unidades exatamente como no cadastro do ensaio.

## Como trabalhar

- Uma tarefa por vez, na ordem do plano em `docs/06-decisoes.md` (seção "Plano de construção").
- Antes de codar um caso de uso, releia a seção dele em `docs/02-casos-de-uso.md`.
- Ao terminar: `pytest` verde, `ruff check` limpo e, se mexeu no banco, `rodar_local.sh` verde.
