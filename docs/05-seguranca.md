# Segurança e LGPD · regras de implementação

Resumo operacional do documento de arquitetura de 20/11/2026 (revisão completa, com justificativas e fontes). Aqui ficam só as regras que o código precisa seguir.

## Sessão e autenticação

| Regra | Implementação |
| --- | --- |
| Cliente Supabase por sessão | `st.session_state["_sb"]`, criado no login com a chave publishable |
| Identidade separada dos widgets | `st.session_state["_auth"]` (id, nome, nível, permissões, `login_em`, `ultimo_acesso`); nenhum widget usa `key` começando com `_` |
| Expiração | 30 min sem uso ou 10 h desde o login, checado no topo de cada rerun |
| Logout | `sign_out()` + `st.session_state.clear()` + `st.rerun()` |
| Força bruta | Antes de chamar o Auth: `rpc('reservar_tentativa', tipo, e-mail)` confere o limite e grava a tentativa como falha num passo só, com trava por chave (sessões em paralelo não ganham palpites extras); `null` = no limite. Sucesso: `rpc('registrar_login_sucesso')`, depois de conferir que a conta tem acesso. Mensagem única "e-mail ou senha inválidos". Limite do Supabase (429), erro 5xx ou falha de rede devolve a reserva (`liberar_tentativa`, só falha com menos de 2 min): todas as chamadas saem do mesmo servidor, e contar bloquearia quem só tentou entrar durante a saturação. Três contadores separados (5 falhas em 15 min): `senha` (login, por e-mail), `codigo` (código de recuperação, por e-mail, zera a cada código novo pedido) e `troca` (senha atual na troca logado, por usuário). Não existe mais RPC que grave falha sem reservar (auditoria de 21/12, achados 1, 2, 4 e 5) |
| Limite do bloqueio | O bloqueio de 5 tentativas é aplicado pelo app. Quem tiver a URL e a chave publishable e chamar o Supabase Auth direto só esbarra nos limites por IP do próprio Auth (painel: Authentication > Rate Limits). O plano gratuito não tem o hook que deixaria o banco recusar a senha; por isso a chave fica fora do repositório e os limites do painel devem ficar baixos |
| Esqueci minha senha | Código de 6 dígitos por e-mail (`reset_password_for_email` + `verify_otp` type `recovery`), não link: o Streamlit não lê o token depois do `#`. Envio com mensagem neutra (não revela se a conta existe), no máximo 3 pedidos por e-mail por hora (`pode_enviar_codigo`, vale para qualquer e-mail digitado). Antes de conferir: `reservar_tentativa('codigo')`, contador separado do login, para que senha errada digitada por terceiros não impeça o dono de recuperar a conta. Depois de gravar: `registrar_senha_redefinida()` (encerra os bloqueios de senha e de código, auditoria `SENHA_REDEFINIDA`) e a sessão aberta pelo código **vira o login no app**, com as mesmas checagens de acesso do login (conta ativa, permissões, `LOGIN` na auditoria) e `sign_out` das outras sessões. Se a senha nova for recusada, a sessão do código é encerrada |
| Troca de senha logado | Confere a senha atual com o contador `troca` do próprio usuário (falhas de login de terceiros no mesmo e-mail não impedem a troca); encerra as outras sessões da conta (`sign_out` com `scope: others`); auditoria `SENHA_ALTERADA` |
| Texto vindo de dados | Texto do arquivo importado ou do cadastro passa por `formatos.texto_literal()` antes de `st.write`/`st.markdown`/`st.caption`/`st.warning`: o Streamlit escapa HTML, mas não Markdown (imagem externa, link) |
| Planilha | Além dos limites de bytes (10 MB, 100 MB descompactados, 50 MB por parte do zip), uma varredura com `iterparse` (defusedxml) **antes do openpyxl** recusa mais de 50.000 linhas, 2.000 colunas (contadas por célula e pelo endereço), 5 milhões de células ou 200.000 textos compartilhados, descartando cada elemento lido. O openpyxl monta a linha inteira e a tabela de textos inteira antes de qualquer teto; `ler_linhas` confere os mesmos tetos de novo como segunda barreira (auditoria de 21/12, achados 3 e 13) |
| Tabelas da tela | Sem CSV nem cópia (`client.disableDataExport`); dado sai só pela UC07, auditada e com fórmulas neutralizadas. Tabela com seleção usa `telas.chave_lista` e botões com o id do registro na chave, para a ação não cair em outro registro se a lista mudar |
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
- PDF do UC12 (legislação): 10 MB, `%PDF-`, até 50 páginas, só `.pdf`; lido com `pdfplumber` (só texto e posição das palavras, nada é executado) **num processo separado** (`pipeline/pdf_isolado.py`, `python -I`) com teto de 50 MB descompactados no total, 20.000 caracteres por página, 1 GB de memória (Linux) e 30 s; o que estourar derruba só esse processo (auditoria de 21/12, achado 15). Não é guardado.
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
