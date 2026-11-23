"""Início · fila de trabalho: o que espera por cada tarefa que o usuário pode fazer."""

from login import cliente, exigir_permissao, usuario_logado

exigir_permissao("amostra.ver")

import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from repositorio import inicio as repo  # noqa: E402

auth = usuario_logado()
assert auth is not None  # garantido por exigir_permissao
st.title(f"Olá, {auth['nome']}")
st.caption(f"{auth['cargo']} · nível {auth['nivel']}")

st.write(
    "Envie a planilha exportada do UltraLIMS para validar, avaliar a conformidade com as legislações "
    "cadastradas e gerar o parecer sugerido. O fluxo segue: importação e pendências → liberação do lote → "
    "conferência → aprovação → exportação."
)

cartoes = repo.cartoes_visiveis(auth["permissoes"])
if cartoes:
    st.subheader("Esperando por você")
    contagens: dict[str, int | None] = {}
    falha: Exception | None = None
    try:
        sb = cliente()
    except Exception as e:
        sb, falha = None, e
    with st.spinner("Contando o que espera por você…"):
        for c in cartoes:
            if sb is None:
                contagens[c.chave] = None
                continue
            try:
                contagens[c.chave] = repo.contar(sb, c.chave, auth["nivel"])
            except Exception as e:  # um cartão com erro não derruba os outros
                contagens[c.chave] = None
                falha = falha or e

    colunas = st.columns(3)
    for i, c in enumerate(cartoes):
        with colunas[i % 3].container(border=True):
            n = contagens[c.chave]
            st.metric(c.titulo, "—" if n is None else n, help=c.ajuda)
            st.page_link(c.pagina, label=c.rotulo_link, icon=":material/arrow_forward:")
    if falha is not None:
        tratar_erro(falha, "inicio.contagens")
    elif not any(contagens.values()):
        st.success("Nada esperando por você no momento.")
else:
    st.page_link("pages/consulta.py", label="Consultar amostras", icon=":material/search:")
