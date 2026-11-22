"""UC14 · Consultar trilha de auditoria. Somente leitura: filtros por usuário, entidade, amostra e período."""

from login import cliente, exigir_permissao

exigir_permissao("auditoria.ver")

from datetime import date, timedelta  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br  # noqa: E402
from pipeline.auditoria import ROTULO_ENTIDADE, alteracoes, resumo, rotulo_acao, rotulo_entidade  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import auditoria as repo  # noqa: E402

sb = cliente()
st.title("Trilha de auditoria")
st.caption("Quem fez o quê e quando. Os registros são gravados pelo banco e não podem ser alterados nem apagados.")

try:
    nomes = repo.usuarios(sb)
except Exception as e:
    tratar_erro(e, "auditoria.usuarios")
    st.stop()

hoje = date.today()
c1, c2, c3 = st.columns(3)
inicio = c1.date_input("De", hoje - timedelta(days=7), format="DD/MM/YYYY")
fim = c2.date_input("até", hoje, format="DD/MM/YYYY")
codigo = c3.text_input("Amostra (código interno)", placeholder="ex.: 70002/2026", max_chars=40)
c4, c5 = st.columns(2)
id_usuario = c4.selectbox("Usuário", [None, *nomes], format_func=lambda i: "Todos" if i is None else nomes[i])
entidade = c5.selectbox(
    "Entidade", [None, *ROTULO_ENTIDADE], format_func=lambda e: "Todas" if e is None else rotulo_entidade(e)
)

try:
    linhas, cortado = repo.buscar(sb, repo.Filtros(inicio, fim, id_usuario, entidade, codigo.strip() or None))
except ErroNegocio as e:
    st.error(str(e))
    st.stop()
except Exception as e:
    tratar_erro(e, "auditoria.buscar")
    st.stop()
if not linhas:
    st.info("Nenhum registro com esses filtros.")
    st.stop()
if cortado:
    st.warning(f"Mostrando os {repo.LIMITE} registros mais recentes. Refine os filtros para ver os demais.")

tabela = pd.DataFrame(
    {
        "Quando": [data_br(x["quando"], com_hora=True) for x in linhas],
        "Usuário": [nomes.get(x["id_usuario"], "sistema") if x["id_usuario"] else "sistema" for x in linhas],
        "Ação": [rotulo_acao(x["acao"]) for x in linhas],
        "Entidade": [rotulo_entidade(x["entidade"]) for x in linhas],
        "Registro": [x["id_entidade"] or "" for x in linhas],
        "Resumo": [resumo(x) for x in linhas],
    }
)
sel = st.dataframe(
    tabela, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="tab_auditoria"
)
st.caption(f"{len(linhas)} registro(s). Selecione uma linha para ver o antes e o depois.")

if sel.selection.rows:
    x = linhas[sel.selection.rows[0]]
    st.subheader(f"{rotulo_acao(x['acao']).capitalize()} · {rotulo_entidade(x['entidade'])} {x['id_entidade'] or ''}")
    if x["detalhe"]:
        st.text(x["detalhe"])
    if mudancas := alteracoes(x["antes"], x["depois"]):
        st.dataframe(pd.DataFrame(mudancas, columns=["Campo", "Antes", "Depois"]), hide_index=True, width="stretch")
