"""UC01 · Login, sessão e autorização. Módulo importado pelo main.py e pelas páginas (não é página).

Regras em docs/05-seguranca.md:
- cliente Supabase por sessão em st.session_state["_sb"], com a chave publishable;
- identidade em st.session_state["_auth"] (nenhum widget usa key começando com "_");
- expira com 30 min sem uso ou 10 h desde o login;
- força bruta: reservar_tentativa (confere e grava num passo) / liberar_tentativa (429, 5xx) /
  registrar_login_sucesso, mensagem única. Contadores separados: senha (login, por e-mail), codigo
  (recuperação, por e-mail, zera a cada código novo) e troca (senha atual na troca, por usuário);
- "Esqueci minha senha": código de 6 dígitos por e-mail (verify_otp type recovery), mensagem neutra
  no envio; com o código certo grava a senha nova e já entra no app.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import streamlit as st
from supabase import AuthApiError, Client, create_client

from erros import MSG_SEM_PERMISSAO, registrar_acesso_negado, tratar_erro
from formatos import texto_literal

log = logging.getLogger("ist")

INATIVIDADE_MAXIMA = timedelta(minutes=30)
DURACAO_MAXIMA = timedelta(hours=10)
MSG_LOGIN_INVALIDO = "E-mail ou senha inválidos. Após 5 tentativas o acesso fica bloqueado por 15 minutos."
MSG_SEM_ACESSO = "Sua conta não tem acesso ao sistema. Procure o Gerente técnico."
MSG_CODIGO_INVALIDO = "Código inválido ou expirado. Após 5 tentativas erradas, peça um código novo."
MSG_TROCA_BLOQUEADA = "Muitas tentativas com a senha atual errada. Aguarde 15 minutos para tentar de novo."
MSG_SERVICO_OCUPADO = "O serviço de login está ocupado no momento. Aguarde alguns minutos e tente de novo."
MSG_LIMITE_CODIGO = (
    "Já foram pedidos 3 códigos para este e-mail na última hora. Use o último código recebido ou aguarde."
)


# ---------------------------------------------------------------------------
# Regras puras (testadas em tests/test_login.py)
# ---------------------------------------------------------------------------
def motivo_expiracao(login_em: datetime, ultimo_acesso: datetime, agora: datetime) -> str | None:
    """'inatividade', 'duracao' ou None se a sessão ainda vale."""
    if agora - login_em > DURACAO_MAXIMA:
        return "duracao"
    if agora - ultimo_acesso > INATIVIDADE_MAXIMA:
        return "inatividade"
    return None


def permissoes_da_resposta(dados: object) -> frozenset[str]:
    """minhas_permissoes() devolve setof text; o PostgREST pode mandar ['a'] ou [{'minhas_permissoes': 'a'}]."""
    if not isinstance(dados, list):
        return frozenset()
    codigos = (next(iter(d.values()), None) if isinstance(d, dict) else d for d in dados)
    return frozenset(c for c in codigos if isinstance(c, str))


TAMANHO_MINIMO_SENHA = 10


def erros_nova_senha(atual: str, nova: str, confirmacao: str) -> list[str]:
    erros = []
    if len(nova) < TAMANHO_MINIMO_SENHA:
        erros.append(f"A nova senha precisa ter pelo menos {TAMANHO_MINIMO_SENHA} caracteres.")
    if nova == atual:
        erros.append("A nova senha precisa ser diferente da atual.")
    if nova != confirmacao:
        erros.append("A confirmação não confere com a nova senha.")
    return erros


def normalizar_codigo(texto: str) -> str:
    """O código pode vir colado do e-mail com espaços ou hífen ('123 456', '123-456')."""
    return re.sub(r"[\s-]", "", texto)


def erros_redefinicao(codigo: str, nova: str, confirmacao: str) -> list[str]:
    erros = []
    # O Supabase manda 6 dígitos por padrão; aceita até 10 se o painel mudar o tamanho do código
    if not re.fullmatch(r"\d{6,10}", normalizar_codigo(codigo)):
        erros.append("Digite o código de 6 dígitos que chegou no e-mail.")
    if len(nova) < TAMANHO_MINIMO_SENHA:
        erros.append(f"A nova senha precisa ter pelo menos {TAMANHO_MINIMO_SENHA} caracteres.")
    if nova != confirmacao:
        erros.append("A confirmação não confere com a nova senha.")
    return erros


# ---------------------------------------------------------------------------
# Sessão
# ---------------------------------------------------------------------------
def _novo_cliente() -> Client:
    cfg = st.secrets["supabase"]
    return create_client(cfg["url"], cfg["publishable_key"])


def cliente() -> Client:
    """Cliente Supabase desta sessão (nunca compartilhado entre usuários)."""
    if "_sb" not in st.session_state:
        st.session_state["_sb"] = _novo_cliente()
    return st.session_state["_sb"]


def usuario_logado() -> dict[str, Any] | None:
    return st.session_state.get("_auth")


def tem_permissao(codigo: str) -> bool:
    auth = usuario_logado()
    return auth is not None and codigo in auth["permissoes"]


def exigir_permissao(codigo: str) -> None:
    """Primeira linha de toda página e de toda função que grava. Para a execução se não houver permissão."""
    auth = usuario_logado()
    if auth is None:
        st.warning("Sua sessão terminou. Entre novamente.")
        st.stop()
        return
    if codigo not in auth["permissoes"]:
        log.warning("acesso negado permissao=%s usuario=%s", codigo, auth["id"])
        registrar_acesso_negado("permissao", codigo)
        st.error(MSG_SEM_PERMISSAO)
        st.stop()


def verificar_sessao() -> None:
    """Chamado no topo de cada rerun (main.py). Encerra a sessão expirada; senão, renova o último acesso."""
    auth = usuario_logado()
    if auth is None:
        return
    agora = datetime.now(UTC)
    motivo = motivo_expiracao(auth["login_em"], auth["ultimo_acesso"], agora)
    if motivo is None:
        auth["ultimo_acesso"] = agora
        return
    log.info("sessao expirada motivo=%s usuario=%s", motivo, auth["id"])
    _encerrar()
    st.session_state["aviso_login"] = (
        "Sessão encerrada após 30 minutos sem uso." if motivo == "inatividade" else "Sessão encerrada após 10 horas."
    )


# ---------------------------------------------------------------------------
# Login e logout
# ---------------------------------------------------------------------------
def erro_de_servico(erro: AuthApiError) -> bool:
    """Limite de requisições (429) ou falha do Supabase (5xx): não é senha nem código errado.

    Todas as chamadas saem do mesmo servidor, então o 429 por IP atinge todo mundo; contar como
    falha bloquearia quem só tentou entrar durante a saturação.
    """
    status = getattr(erro, "status", 0) or 0
    return status == 429 or status >= 500


def _liberar(sb: Client, id_tentativa: int) -> None:
    """Devolve a reserva quando a recusa não foi senha nem código errado (429, 5xx, rede)."""
    try:
        sb.rpc("liberar_tentativa", {"p_id": id_tentativa}).execute()
    except Exception:
        log.exception("falha ao liberar a reserva de tentativa")


def _abrir_sessao(sb: Client, id_usuario: str) -> str | None:
    """Com a conta já autenticada no Supabase, confere o acesso e abre a sessão do app. None se deu certo."""
    permissoes = permissoes_da_resposta(sb.rpc("minhas_permissoes").execute().data)
    linhas = sb.table("usuario").select("nome, cargo(nome, nivel)").eq("id_usuario", id_usuario).execute().data
    perfil = cast(list[dict[str, Any]], linhas)
    if not permissoes or not perfil:  # sem linha em usuario, ou inativo
        log.warning("login sem acesso usuario=%s", id_usuario)
        sb.auth.sign_out()
        st.session_state.pop("_sb", None)
        return MSG_SEM_ACESSO
    sb.rpc("registrar_login_sucesso").execute()  # depois da checagem: conta sem acesso não zera o contador

    agora = datetime.now(UTC)
    st.session_state["_auth"] = {
        "id": id_usuario,
        "nome": perfil[0]["nome"],
        "cargo": perfil[0]["cargo"]["nome"],
        "nivel": perfil[0]["cargo"]["nivel"],
        "permissoes": permissoes,
        "login_em": agora,
        "ultimo_acesso": agora,
    }
    log.info("login usuario=%s", id_usuario)
    return None


def entrar(email: str, senha: str) -> str | None:
    """Tenta o login. Devolve a mensagem de erro para a tela, ou None se deu certo.

    A tentativa é reservada (e já conta como falha) antes de chamar o Supabase Auth, num passo só no
    banco: sessões em paralelo não ganham palpites extras. Sucesso zera o contador; 429/5xx devolve a reserva.
    """
    email = email.strip()
    if not email or not senha:
        return MSG_LOGIN_INVALIDO
    sb = cliente()
    id_tentativa = sb.rpc("reservar_tentativa", {"p_tipo": "senha", "p_email": email}).execute().data
    if id_tentativa is None:
        log.info("login bloqueado por excesso de tentativas")
        return MSG_LOGIN_INVALIDO
    try:
        resposta = sb.auth.sign_in_with_password({"email": email, "password": senha})
    except AuthApiError as e:
        if erro_de_servico(e):
            log.warning("login recusado pelo Supabase status=%s codigo=%s", e.status, e.code)
            _liberar(sb, id_tentativa)
            return MSG_SERVICO_OCUPADO
        return MSG_LOGIN_INVALIDO
    except Exception:
        _liberar(sb, id_tentativa)
        raise

    if resposta.user is None:  # pragma: no cover - o Supabase levanta AuthApiError antes
        return MSG_LOGIN_INVALIDO
    return _abrir_sessao(sb, resposta.user.id)


def alterar_senha(atual: str, nova: str, confirmacao: str) -> str | None:
    """Confere a senha atual e troca. Devolve a mensagem de erro ou None.

    O contador é do próprio usuário (tipo troca): falhas de login de terceiros no mesmo e-mail não
    impedem quem já está logado de trocar a senha.
    """
    if erros := erros_nova_senha(atual, nova, confirmacao):
        return " ".join(erros)
    auth = usuario_logado()
    sb = cliente()
    usuario = sb.auth.get_user()
    email = usuario.user.email if usuario and usuario.user else None
    if auth is None or not email:
        return "Sua sessão terminou. Entre novamente."
    id_tentativa = sb.rpc("reservar_tentativa", {"p_tipo": "troca"}).execute().data
    if id_tentativa is None:
        log.warning("troca de senha bloqueada por excesso de tentativas usuario=%s", auth["id"])
        return MSG_TROCA_BLOQUEADA
    try:
        sb.auth.sign_in_with_password({"email": email, "password": atual})
    except AuthApiError as e:
        if erro_de_servico(e):
            log.warning("troca de senha recusada pelo Supabase status=%s codigo=%s", e.status, e.code)
            _liberar(sb, id_tentativa)
            return MSG_SERVICO_OCUPADO
        log.warning("senha atual incorreta na troca de senha usuario=%s", auth["id"])
        return "Senha atual incorreta. Após 5 tentativas a troca de senha fica bloqueada por 15 minutos."
    except Exception:
        _liberar(sb, id_tentativa)
        raise
    try:
        sb.rpc("concluir_troca_senha").execute()
    except Exception:  # só zera o contador; não impede a troca
        log.exception("falha ao concluir a tentativa de troca usuario=%s", auth["id"])
    try:
        sb.auth.update_user({"password": nova})
    except AuthApiError as e:
        log.warning("troca de senha recusada pelo Supabase usuario=%s codigo=%s", auth["id"], getattr(e, "code", ""))
        return "O Supabase recusou a nova senha. Use uma senha mais longa, com letras e números."
    log.info("senha alterada usuario=%s", auth["id"])
    try:  # quem tinha a senha antiga perde as outras sessões abertas
        sb.auth.sign_out({"scope": "others"})
    except Exception:
        log.exception("falha ao encerrar as outras sessões usuario=%s", auth["id"])
    try:
        sb.rpc("registrar_evento", {"p_acao": "SENHA_ALTERADA", "p_entidade": "usuario"}).execute()
    except Exception:  # a senha já mudou: falha na auditoria não vira erro na tela
        log.exception("falha ao registrar SENHA_ALTERADA usuario=%s", auth["id"])
    return None


# ---------------------------------------------------------------------------
# Esqueci minha senha (antes do login)
# ---------------------------------------------------------------------------
def enviar_codigo(email: str) -> str | None:
    """Pede ao Supabase o e-mail com o código. Devolve aviso só quando o limite do app (por e-mail) barra o pedido.

    Nunca diz se a conta existe: o limite do app vale para qualquer e-mail, e o 429 do Supabase (que pode
    depender de a conta existir) é só registrado no log. Um pedido aceito zera o contador do código.
    """
    email = email.strip()
    sb = cliente()
    if not sb.rpc("pode_enviar_codigo", {"p_email": email}).execute().data:
        log.info("pedido de código barrado pelo limite por e-mail")
        return MSG_LIMITE_CODIGO
    try:
        sb.auth.reset_password_for_email(email)
    except AuthApiError as e:  # limite de envio, por exemplo; a resposta continua neutra
        log.warning("envio do código de redefinição recusado status=%s codigo=%s", e.status, e.code)
    return None


def redefinir_senha(email: str, codigo: str, nova: str, confirmacao: str) -> str | None:
    """Confere o código, grava a nova senha e já entra no app. Devolve a mensagem de erro ou None.

    O código tem contador próprio (tipo codigo), separado do login: senha errada digitada por terceiros
    não impede o dono de recuperar a conta. Como o código prova a posse do e-mail, a sessão que ele abre
    vira o login no app (com as mesmas checagens de acesso do entrar).
    """
    if erros := erros_redefinicao(codigo, nova, confirmacao):
        return " ".join(erros)
    sb = cliente()
    id_tentativa = sb.rpc("reservar_tentativa", {"p_tipo": "codigo", "p_email": email}).execute().data
    if id_tentativa is None:
        log.info("redefinição bloqueada por excesso de tentativas")
        return MSG_CODIGO_INVALIDO
    try:
        resposta = sb.auth.verify_otp({"email": email, "token": normalizar_codigo(codigo), "type": "recovery"})
    except AuthApiError as e:
        if erro_de_servico(e):
            log.warning("conferência do código recusada pelo Supabase status=%s codigo=%s", e.status, e.code)
            _liberar(sb, id_tentativa)
            return MSG_SERVICO_OCUPADO
        return MSG_CODIGO_INVALIDO
    except Exception:
        _liberar(sb, id_tentativa)
        raise
    id_usuario = resposta.user.id if resposta.user else "?"
    fechar_sessao = True  # até o _abrir_sessao assumir, a sessão do código é fechada na saída
    try:
        try:
            sb.auth.update_user({"password": nova})
        except AuthApiError as e:
            log.warning("nova senha recusada na redefinição usuario=%s codigo=%s", id_usuario, getattr(e, "code", ""))
            if getattr(e, "code", "") == "same_password":
                return "A nova senha precisa ser diferente da anterior. Peça um novo código e tente de novo."
            return (
                "O Supabase recusou a nova senha. Use uma senha mais longa, com letras e números, "
                "e peça um novo código."
            )
        log.info("senha redefinida pelo código usuario=%s", id_usuario)
        try:
            sb.rpc("registrar_senha_redefinida").execute()
        except Exception:  # a senha já mudou: falha na auditoria não vira erro na tela
            log.exception("falha ao registrar SENHA_REDEFINIDA usuario=%s", id_usuario)
        fechar_sessao = False  # daqui em diante o _abrir_sessao cuida (faz sign_out se a conta não tem acesso)
        if erro := _abrir_sessao(sb, id_usuario):
            return erro
        try:  # quem tinha a senha antiga perde as outras sessões abertas
            sb.auth.sign_out({"scope": "others"})
        except Exception:
            log.exception("falha ao encerrar as outras sessões usuario=%s", id_usuario)
        return None
    finally:
        if fechar_sessao:  # senha recusada ou erro inesperado: a sessão do código não fica aberta
            try:
                sb.auth.sign_out()
            except Exception:
                log.exception("falha ao encerrar a sessão da redefinição usuario=%s", id_usuario)
            st.session_state.pop("_sb", None)


def _encerrar() -> None:
    """Sai do Supabase e limpa a sessão do Streamlit (sem rerun)."""
    sb = st.session_state.get("_sb")
    auth = usuario_logado()
    if sb is not None and auth is not None:
        # separados: falha na auditoria (ex.: conta desativada no meio da sessão) não pode pular o sign_out
        try:
            sb.rpc("registrar_evento", {"p_acao": "LOGOUT", "p_entidade": "usuario"}).execute()
        except Exception:
            log.exception("falha ao registrar LOGOUT usuario=%s", auth["id"])
        try:
            sb.auth.sign_out()
        except Exception:
            log.exception("falha no logout usuario=%s", auth["id"])
    st.session_state.clear()


def sair() -> None:
    _encerrar()
    st.rerun()


def _tela_recuperacao(rec: dict[str, str]) -> None:
    """Esqueci minha senha: 1) e-mail; 2) código + nova senha. Estado em st.session_state["_recuperacao"]."""
    st.subheader("Redefinir senha")
    if "email" not in rec:
        st.caption("Informe o e-mail da sua conta. Vamos enviar um código de 6 dígitos para você criar uma senha nova.")
        with st.form("form_recuperar", clear_on_submit=True):
            email = st.text_input("E-mail", autocomplete="username")
            enviado = st.form_submit_button("Enviar código", type="primary")
        if enviado and email.strip():
            try:
                aviso = enviar_codigo(email)
            except Exception as e:
                tratar_erro(e, "senha.recuperar")
                return
            rec["email"] = email.strip()
            if aviso:
                st.session_state["aviso_recuperacao"] = aviso
            st.rerun()
    else:
        if aviso := st.session_state.pop("aviso_recuperacao", None):
            st.warning(aviso)
        st.info(
            f"Se **{texto_literal(rec['email'])}** estiver cadastrado, enviamos um código de 6 dígitos. "
            "Ele vale por 15 minutos. "
            "Confira também a caixa de spam."
        )
        with st.form("form_redefinir", clear_on_submit=True):
            codigo = st.text_input("Código do e-mail", max_chars=12, autocomplete="one-time-code")
            nova = st.text_input("Nova senha (pelo menos 10 caracteres)", type="password", autocomplete="new-password")
            confirmacao = st.text_input("Repita a nova senha", type="password", autocomplete="new-password")
            enviado = st.form_submit_button("Redefinir senha", type="primary")
        if enviado:
            try:
                erro = redefinir_senha(rec["email"], codigo, nova, confirmacao)
            except Exception as e:
                tratar_erro(e, "senha.redefinir")
                return
            if erro:
                st.error(erro)
            else:
                st.session_state.pop("_recuperacao", None)  # já está logado: o rerun abre o app
                st.rerun()
        col1, col2 = st.columns(2)
        if col1.button("Reenviar código", type="tertiary", icon=":material/refresh:"):
            try:
                aviso = enviar_codigo(rec["email"])
            except Exception as e:
                tratar_erro(e, "senha.recuperar")
            else:
                if aviso:
                    st.warning(aviso)
                else:
                    st.toast("Pedido de novo código enviado. Aguarde 1 minuto entre um pedido e outro.")
        if col2.button("Usar outro e-mail", type="tertiary", icon=":material/alternate_email:"):
            rec.pop("email", None)
            st.rerun()
    if st.button("Voltar para o login", type="tertiary", icon=":material/arrow_back:"):
        st.session_state.pop("_recuperacao", None)
        st.rerun()


def tela_login() -> None:
    """Página única de quem não está logado."""
    st.title("Motor de Conformidade IST Blumenau")
    if aviso := st.session_state.pop("aviso_login", None):
        st.info(aviso)
    if (rec := st.session_state.get("_recuperacao")) is not None:
        _tela_recuperacao(rec)
        return
    with st.form("form_login", clear_on_submit=True):
        email = st.text_input("E-mail", autocomplete="username")
        senha = st.text_input("Senha", type="password", autocomplete="current-password")
        enviado = st.form_submit_button("Entrar", type="primary")
    mensagem = st.container()  # erro do login logo abaixo do formulário, acima do "Esqueci minha senha"
    if st.button("Esqueci minha senha", type="tertiary", icon=":material/lock_reset:"):
        st.session_state["_recuperacao"] = {}
        st.rerun()
    if not enviado:
        return
    with mensagem:
        try:
            erro = entrar(email, senha)
        except Exception as e:
            tratar_erro(e, "login")
            return
        if erro:
            st.error(erro)
        else:
            st.rerun()
