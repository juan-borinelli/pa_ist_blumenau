# Segurança e LGPD · regras de implementação

Resumo operacional do documento de arquitetura de 20/11/2026 (revisão completa, com justificativas e fontes). Aqui ficam só as regras que o código precisa seguir.

## Sessão e autenticação

| Regra | Implementação |
| --- | --- |
| Cliente Supabase por sessão | `st.session_state["_sb"]`, criado no login com a chave publishable |
| Identidade separada dos widgets | `st.session_state["_auth"]` (id, nome, nível, permissões, `login_em`, `ultimo_acesso`); nenhum widget usa `key` começando com `_` |
| Expiração | 30 min sem uso ou 10 h desde o login, checado no topo de cada rerun |
| Logout | `sign_out()` + `st.session_state.clear()` + `st.rerun()` |
| Força bruta | Antes do login: `rpc('login_bloqueado')`. Falha: `rpc('registrar_falha_login')`. Sucesso: `rpc('registrar_login_sucesso')`. Mensagem única "e-mail ou senha inválidos" |
| Esqueci minha senha | Código de 6 dígitos por e-mail (`reset_password_for_email` + `verify_otp` type `recovery`), não link: o Streamlit não lê o token depois do `#`. Envio com mensagem neutra (não revela se a conta existe). Antes de conferir: `login_bloqueado`; código errado: `registrar_falha_login`. Depois de gravar: `registrar_senha_redefinida()` (encerra o bloqueio, auditoria `SENHA_REDEFINIDA`) e `sign_out()`: a sessão aberta pelo código não vira login no app |
| Troca de senha logado | Confere a senha atual (conta como tentativa); auditoria `SENHA_ALTERADA` |
| Cadastro público | Desligado no painel do Supabase; contas por convite (UC13) |
| Persistência após F5 | Não no MVP (evita refresh token em cookie legível por JavaScript) |
| MFA | Evolução, para nível 3 |

## Autorização

- `minhas_permissoes()` carregada no login e guardada em `_auth["permissoes"]`.
- `st.navigation` montado só com as páginas permitidas; cada página chama `exigir_permissao()` na primeira linha.
- O banco confere de novo (RLS e triggers). Erro `42501` do Postgres vira "Você não tem permissão para esta ação" e um evento `ACESSO_NEGADO` na auditoria.

## Streamlit

```toml
# .streamlit/config.toml
[server]
headless = true
enableXsrfProtection = true
enableCORS = true
maxUploadSize = 10

[client]
showErrorDetails = "none"
toolbarMode = "viewer"

[browser]
gatherUsageStats = false
```

- `st.cache_data(ttl=600)` só para catálogos; `st.cache_resource` nunca com cliente de usuário.
- Sem HTML com dados; sem traceback na tela.

## Upload e exportação

- Validação no servidor: 10 MB, `PK\x03\x04`, ≤ 100 MB descompactado, ≤ 500 entradas no ZIP, sem `vbaProject.bin`, só `.xlsx`.
- PDF do UC12 (legislação): 10 MB, `%PDF-`, até 50 páginas, só `.pdf`; lido com `pdfplumber` (só texto e posição das palavras, nada é executado); não é guardado.
- `openpyxl` com `read_only=True, data_only=True` e `defusedxml` instalado.
- Processamento em `BytesIO`; o arquivo não é gravado em disco nem no banco (só o hash SHA-256).
- Exportação: prefixar `'` em textos que começam com `= + - @ \t \r`; números continuam números.

## Segredos

- `.streamlit/secrets.toml` e `.env` no `.gitignore`. No Community Cloud, pelo gerenciador de secrets.
- O app tem só a seção `[supabase]` com `url` e `publishable_key` (do projeto em que roda). A chave secret fica fora do app.
- `gitleaks` no pre-commit e no CI.

## LGPD

| Dado | Onde | Cuidado |
| --- | --- | --- |
| Funcionários (nome, matrícula, registro) | `usuario` | E-mail só no Supabase Auth; desativar, não apagar |
| Contatos de clientes | `cliente.email`, `telefone` | Só o necessário |
| Coordenadas de pontos | `ponto_coleta` | Não duplicar; base de demonstração com 2 casas decimais |
| Logs de acesso | `auditoria`, `tentativa_login` (e-mail em hash) | Tentativas apagadas após 90 dias |

- Nada de dado real no repositório, no Community Cloud ou em issue.
- Logs de aplicação: UUID do usuário, nunca e-mail; nunca senha, token, conteúdo de arquivo ou `session_state` inteiro.
