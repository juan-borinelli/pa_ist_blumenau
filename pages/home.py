from login import exigir_permissao, usuario_logado

exigir_permissao("amostra.ver")

import streamlit as st  # noqa: E402

auth = usuario_logado()
assert auth is not None  # garantido por exigir_permissao
st.title(f"Olá, {auth['nome']}")
st.caption(f"{auth['cargo']} · nível {auth['nivel']}")

st.write(
    "Envie a planilha exportada do UltraLIMS para validar, avaliar a conformidade com as legislações "
    "cadastradas e gerar o parecer sugerido."
)
st.info("As telas de importação, conferência e aprovação entram nas próximas etapas.")

with st.expander("Suas permissões"):
    for codigo in sorted(auth["permissoes"]):
        st.write(f"- `{codigo}`")
