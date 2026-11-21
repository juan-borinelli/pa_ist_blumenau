"""Tratamento de erros do app: log no servidor com id de correlação, só o id na tela.

Ver docs/05-seguranca.md. Nunca st.write(e) nem st.exception.
"""

from __future__ import annotations

import logging
import uuid

import streamlit as st
from postgrest.exceptions import APIError

log = logging.getLogger("ist")

MSG_SEM_PERMISSAO = "Você não tem permissão para esta ação."


def id_usuario_logado() -> str | None:
    auth = st.session_state.get("_auth")
    return auth["id"] if auth else None


def registrar_acesso_negado(entidade: str, detalhe: str | None = None) -> None:
    """Grava ACESSO_NEGADO na auditoria. Falha aqui não pode esconder a negação original."""
    sb = st.session_state.get("_sb")
    if sb is None or id_usuario_logado() is None:
        return
    try:
        sb.rpc("registrar_evento", {"p_acao": "ACESSO_NEGADO", "p_entidade": entidade, "p_detalhe": detalhe}).execute()
    except Exception:
        log.exception("falha ao registrar ACESSO_NEGADO usuario=%s", id_usuario_logado())


def tratar_erro(erro: Exception, contexto: str) -> None:
    """Mostra uma mensagem segura ao usuário e loga o detalhe no servidor."""
    if isinstance(erro, APIError) and erro.code == "42501":
        log.warning("acesso negado pelo banco contexto=%s usuario=%s", contexto, id_usuario_logado())
        registrar_acesso_negado(contexto)
        st.error(MSG_SEM_PERMISSAO)
        return
    correlacao = uuid.uuid4().hex[:12]
    log.exception("erro id=%s contexto=%s usuario=%s", correlacao, contexto, id_usuario_logado())
    st.error(f"Ocorreu um erro inesperado. Informe este código ao suporte: {correlacao}")
