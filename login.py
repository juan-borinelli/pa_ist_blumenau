"""UC01 · Login, sessão e autorização. Módulo importado pelo main.py e pelas páginas (não é página).

Regras em docs/05-seguranca.md:
- cliente Supabase por sessão em st.session_state["_sb"], com a chave publishable;
- identidade em st.session_state["_auth"] (nenhum widget usa key começando com "_");
- expira com 30 min sem uso ou 10 h desde o login;
- força bruta: login_bloqueado / registrar_falha_login / registrar_login_sucesso, mensagem única;
- "Esqueci minha senha": código de 6 dígitos por e-mail (verify_otp type recovery), mensagem neutra
  no envio e o mesmo bloqueio de 5 tentativas na conferência do código.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import streamlit as st
from supabase import AuthApiError, Client, create_client

from erros import MSG_SEM_PERMISSAO, registrar_acesso_negado, tratar_erro

log = logging.getLogger("ist")

INATIVIDADE_MAXIMA = timedelta(minutes=30)
DURACAO_MAXIMA = timedelta(hours=10)
MSG_LOGIN_INVALIDO = "E-mail ou senha inválidos. Após 5 tentativas o acesso fica bloqueado por 15 minutos."
MSG_SEM_ACESSO = "Sua conta não tem acesso ao sistema. Procure o Gerente técnico."
MSG_CODIGO_INVALIDO = "Código inválido ou expirado. Após 5 tentativas o acesso fica bloqueado por 15 minutos."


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
def entrar(email: str, senha: str) -> str | None:
    """Tenta o login. Devolve a mensagem de erro para a tela, ou None se deu certo."""
    email = email.strip()
    if not email or not senha:
        return MSG_LOGIN_INVALIDO
    sb = cliente()
    if sb.rpc("login_bloqueado", {"p_email": email}).execute().data:
        log.info("login bloqueado por excesso de tentativas")
        return MSG_LOGIN_INVALIDO
    try:
        resposta = sb.auth.sign_in_with_password({"email": email, "password": senha})
    except AuthApiError:
        sb.rpc("registrar_falha_login", {"p_email": email}).execute()
        return MSG_LOGIN_INVALIDO

    if resposta.user is None:  # pragma: no cover - o Supabase levanta AuthApiError antes
        return MSG_LOGIN_INVALIDO
    id_usuario = resposta.user.id
    sb.rpc("registrar_login_sucesso").execute()
    permissoes = permissoes_da_resposta(sb.rpc("minhas_permissoes").execute().data)
    linhas = sb.table("usuario").select("nome, cargo(nome, nivel)").eq("id_usuario", id_usuario).execute().data
    perfil = cast(list[dict[str, Any]], linhas)
    if not permissoes or not perfil:  # sem linha em usuario, ou inativo
        log.warning("login sem acesso usuario=%s", id_usuario)
        sb.auth.sign_out()
        st.session_state.pop("_sb", None)
        return MSG_SEM_ACESSO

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


def alterar_senha(atual: str, nova: str, confirmacao: str) -> str | None:
    """Confere a senha atual (conta como tentativa de login) e troca. Devolve a mensagem de erro ou None."""
    if erros := erros_nova_senha(atual, nova, confirmacao):
        return " ".join(erros)
    auth = usuario_logado()
    sb = cliente()
    usuario = sb.auth.get_user()
    email = usuario.user.email if usuario and usuario.user else None
    if auth is None or not email:
        return "Sua sessão terminou. Entre novamente."
    if sb.rpc("login_bloqueado", {"p_email": email}).execute().data:
        return MSG_LOGIN_INVALIDO
    try:
        sb.auth.sign_in_with_password({"email": email, "password": atual})
    except AuthApiError:
        sb.rpc("registrar_falha_login", {"p_email": email}).execute()
        log.warning("senha atual incorreta na troca de senha usuario=%s", auth["id"])
        return "Senha atual incorreta. Após 5 tentativas o acesso fica bloqueado por 15 minutos."
    try:
        sb.auth.update_user({"password": nova})
    except AuthApiError as e:
        log.warning("troca de senha recusada pelo Supabase usuario=%s codigo=%s", auth["id"], getattr(e, "code", ""))
        return "O Supabase recusou a nova senha. Use uma senha mais longa, com letras e números."
    log.info("senha alterada usuario=%s", auth["id"])
    try:
        sb.rpc("registrar_evento", {"p_acao": "SENHA_ALTERADA", "p_entidade": "usuario"}).execute()
    except Exception:  # a senha já mudou: falha na auditoria não vira erro na tela
        log.exception("falha ao registrar SENHA_ALTERADA usuario=%s", auth["id"])
    return None


# ---------------------------------------------------------------------------
# Esqueci minha senha (antes do login)
# ---------------------------------------------------------------------------
def enviar_codigo(email: str) -> None:
    """Pede ao Supabase o e-mail com o código. Nunca diz se a conta existe (a tela mostra sempre a mesma mensagem)."""
    try:
        cliente().auth.reset_password_for_email(email.strip())
    except AuthApiError as e:  # limite de envio, por exemplo; a resposta continua neutra
        log.warning("envio do código de redefinição recusado codigo=%s", getattr(e, "code", ""))


def redefinir_senha(email: str, codigo: str, nova: str, confirmacao: str) -> str | None:
    """Confere o código (conta como tentativa de login) e grava a nova senha. Devolve a mensagem de erro ou None."""
    if erros := erros_redefinicao(codigo, nova, confirmacao):
        return " ".join(erros)
    sb = cliente()
    if sb.rpc("login_bloqueado", {"p_email": email}).execute().data:
        log.info("redefinição bloqueada por excesso de tentativas")
        return MSG_CODIGO_INVALIDO
    try:
        resposta = sb.auth.verify_otp({"email": email, "token": normalizar_codigo(codigo), "type": "recovery"})
    except AuthApiError:
        sb.rpc("registrar_falha_login", {"p_email": email}).execute()
        return MSG_CODIGO_INVALIDO
    id_usuario = resposta.user.id if resposta.user else "?"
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
        return None
    finally:
        # O código abre uma sessão no Supabase; ela não vira login no app: a pessoa entra de novo com a senha nova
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
                enviar_codigo(email)
            except Exception as e:
                tratar_erro(e, "senha.recuperar")
                return
            rec["email"] = email.strip()
            st.rerun()
    else:
        st.info(
            f"Se **{rec['email']}** estiver cadastrado, enviamos um código de 6 dígitos. Ele vale por 15 minutos. "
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
                st.session_state.pop("_recuperacao", None)
                st.session_state["aviso_login"] = "Senha redefinida. Entre com a nova senha."
                st.rerun()
        col1, col2 = st.columns(2)
        if col1.button("Reenviar código", type="tertiary", icon=":material/refresh:"):
            try:
                enviar_codigo(rec["email"])
            except Exception as e:
                tratar_erro(e, "senha.recuperar")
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
