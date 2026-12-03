# Checklist de produção

Passo a passo para colocar o app no ar com dados reais do IST. Resume as regras de `05-seguranca.md` e o que aprendemos no MVP. Marque cada item antes de importar a primeira planilha real. Produção no ar desde 24/11/2026 (Supabase `pa_ist_blumenau`, sa-east-1; app em https://ist-blumenau.streamlit.app).

## 1. Banco (Supabase)

- [x] **Projeto novo para produção**, na região **São Paulo (sa-east-1)**. O projeto de desenvolvimento está nos EUA e tem dados fictícios: não reaproveitar.
- [x] `supabase link` no projeto novo e `supabase db push` (aplica as migrations em ordem: 19 em 24/11; a 20ª, importação de legislação por PDF, em 30/11; a 21ª, "Esqueci minha senha", em 03/12).
- [x] Rodar `supabase/seed.sql` (cargos, permissões, configuração, regras de correlação) e `supabase/seed_ensaios.sql` (catálogo de ensaios a revisar).
- [x] **Não rodar `supabase/seed_demo.sql`.** Se, por exceção, o projeto de desenvolvimento for promovido, apagar antes os dados do seed_demo (clientes, pontos, lotes e amostras fictícios) e os usuários de teste.
- [x] Conferir o job de limpeza (A10): `select jobname, schedule, active from cron.job;` deve mostrar `ist-limpeza-diaria`, `0 6 * * *`, ativo. Depois do primeiro dia, a UC14 mostra o evento "limpeza automática".
- [x] Painel > **Advisors** (Security e Performance): sem alertas de RLS ou de função exposta. `supabase db lint --remote -s public` sem erros.
- [ ] Backups: confirmar no plano contratado se há backup diário (e por quantos dias). No plano gratuito o projeto pausa após uma semana sem uso.

## 2. Autenticação

- [x] Authentication > Sign In / Providers > Email: **cadastro público desligado** ("Allow new users to sign up").
- [x] Senha mínima de 10 caracteres (igual à tela "Alterar minha senha"). Se o plano permitir, ligar a proteção contra senhas vazadas (não habilitou no plano gratuito).
- [x] Criar o primeiro Gerente técnico (Create new user + Auto Confirm, senha provisória) e cadastrá-lo em `usuario` com cargo 3. Os demais entram pela UC13.
- [x] Site URL e Redirect URLs com o endereço público do app (pré-requisito do convite por e-mail, que hoje está adiado).
- [x] **SMTP próprio, obrigatório para o "Esqueci minha senha" funcionar para o IST.** O e-mail padrão do Supabase só entrega para endereços da equipe do projeto no painel e tem limite baixo por hora. Sem SMTP próprio o painel também não deixa editar os modelos de e-mail. Configurar em Authentication > Emails > SMTP Settings. No desenvolvimento (03/12/2026): conta Gmail dedicada ao projeto, com verificação em duas etapas e **senha de app** (`smtp.gmail.com`, porta 465, limite do Google de ~500 e-mails/dia); nunca a senha de uma conta pessoal. Na produção (03/12/2026) a mesma conta; ideal: remetente do domínio do SENAI/IST (depende da TI deles). Também é pré-requisito do convite por e-mail.
- [x] Modelo **Reset Password** (Authentication > Emails > Templates) com o código `{{ .Token }}` no lugar do link `{{ .ConfirmationURL }}`, em português.
- [ ] Email OTP Length = 6 e Email OTP Expiration = 900 s (15 min), em Authentication > Sign In / Providers > Email.

## 3. App (Streamlit Community Cloud)

- [x] Repositório **privado** (desde 27/11/2026). Ao fechar um repositório, o Community Cloud fecha o app junto: em Sharing, deixar o app público de novo e dar **Reboot app** (o Streamlit precisa ter acesso a repositórios privados no GitHub).
- [x] Secrets só com a seção `[supabase]`: `url` e `publishable_key` **do projeto de produção** (a do desenvolvimento dá "Invalid API key"). A chave secret/service_role nunca vai para o app.
- [x] Python 3.11; `.streamlit/config.toml` versionado (XSRF ligado, `showErrorDetails = "none"`, upload de 10 MB).
- [x] Testar login, expiração (30 min parado) e bloqueio após 5 senhas erradas no endereço público.
- [x] Logs do Community Cloud: sem e-mail, senha, token ou conteúdo de planilha (só UUID e id de correlação).

## 4. Dados e LGPD

- [ ] Planilhas reais só no projeto de produção (Brasil). Nunca no repositório, em issue ou no projeto de desenvolvimento.
- [ ] Cadastrar clientes, pontos (com coordenadas) e legislações padrão de cada ponto antes de importar.
- [ ] Revisar no UC10 os ensaios usados (unidade, analito, "avalia conformidade"); só os revisados entram na avaliação.
- [ ] Prazo de guarda de registros e laudos definido com o IST (pergunta 11). Hoje a auditoria é permanente e as tentativas de login duram 90 dias.

## 5. Parâmetros que dependem do IST

| Configuração | Valor no MVP | Pergunta |
| --- | --- | --- |
| `desvio_k` (alerta de desvio) | 1,2 | 3 |
| Regras de correlação (`regra_correlacao`) | DBO ≤ DQO e outras do seed | 10 |
| `coordenada_tolerancia_m` | 100 m | — |
| Verificação cruzada do VMP da expedição | desligada | 8 |

## 6. Antes de cada versão

- [ ] `uv run pytest` verde, `uv run ruff check` limpo.
- [ ] `./supabase/tests/rodar_local.sh` verde (testes de RLS e fluxo).
- [ ] Migration nova aplicada primeiro no desenvolvimento e testada no app.
