"""Conta · Alterar a própria senha (contas são criadas pelo Gerente com senha provisória, docs/06-decisoes.md)."""

from login import alterar_senha, exigir_permissao

exigir_permissao("amostra.ver")

import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402

st.title("Alterar minha senha")
st.caption("Se você recebeu uma senha provisória do Gerente técnico, troque-a no primeiro acesso.")

with st.form("alterar_senha", clear_on_submit=True):
    atual = st.text_input("Senha atual", type="password", autocomplete="current-password")
    nova = st.text_input("Nova senha (pelo menos 10 caracteres)", type="password", autocomplete="new-password")
    confirmacao = st.text_input("Repita a nova senha", type="password", autocomplete="new-password")
    if st.form_submit_button("Alterar senha", type="primary"):
        try:
            erro = alterar_senha(atual, nova, confirmacao)
        except Exception as e:
            tratar_erro(e, "senha.alterar")
        else:
            if erro:
                st.error(erro)
            else:
                st.success("Senha alterada. Use a nova senha no próximo acesso.")
