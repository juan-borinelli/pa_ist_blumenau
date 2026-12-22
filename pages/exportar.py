"""UC07 · Exportar relatório de conformidade (.xlsx sanitizado, registrado na auditoria)."""

from login import cliente, exigir_permissao

exigir_permissao("relatorio.exportar")

from datetime import date, datetime, timedelta  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import exportacao as repo  # noqa: E402
from telas import ROTULO_CONCLUSIVO, chave_lista, cliente_ponto  # noqa: E402

sb = cliente()
st.title("Exportar relatórios")
st.caption("Só relatórios aprovados. O arquivo leva resultados, VMPs, situação por legislação e o parecer.")

hoje = date.today()
c1, c2 = st.columns(2)
inicio = c1.date_input("Aprovados de", hoje - timedelta(days=30), format="DD/MM/YYYY")
fim = c2.date_input("até", hoje, format="DD/MM/YYYY")
if inicio > fim:
    st.error("A data inicial é depois da final.")
    st.stop()

try:
    aprovados = repo.aprovados(sb, inicio, fim)
except Exception as e:
    tratar_erro(e, "exportar.lista")
    st.stop()
if not aprovados:
    st.info("Nenhum relatório aprovado no período.")
    st.stop()

tabela = pd.DataFrame(
    {
        "Amostra": [r["amostra"]["codigo_interno"] for r in aprovados],
        "Cliente · ponto": [cliente_ponto(r["amostra"]) for r in aprovados],
        "Coleta": [data_br(r["amostra"]["data_hora_coleta"]) for r in aprovados],
        "Conclusão": [ROTULO_CONCLUSIVO.get(r["parecer_conclusivo"], "") for r in aprovados],
        "Aprovado em": [data_br(r["aprovado_em"], com_hora=True) for r in aprovados],
    }
)
sel = st.dataframe(
    tabela,
    hide_index=True,
    width="stretch",
    on_select="rerun",
    selection_mode="multi-row",
    key=chave_lista("tab_exportar", [r["id_relatorio"] for r in aprovados]),
)
escolhidos = [aprovados[i]["id_relatorio"] for i in sel.selection.rows] or [r["id_relatorio"] for r in aprovados]
st.caption(
    f"{len(sel.selection.rows)} selecionado(s)."
    if sel.selection.rows
    else f"Nenhum selecionado: exporta os {len(aprovados)} do período."
)

if st.button(f"Gerar arquivo ({len(escolhidos)} relatório(s))", type="primary", icon=":material/download:"):
    try:
        with st.spinner("Montando o arquivo..."):
            st.session_state["exportacao"] = repo.exportar(sb, escolhidos)
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, "exportar.gerar")

if conteudo := st.session_state.get("exportacao"):
    st.success("Arquivo pronto. A exportação foi registrada na auditoria.")
    st.download_button(
        "Baixar .xlsx",
        conteudo,
        file_name=f"conformidade_{datetime.now():%Y%m%d_%H%M}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        on_click=lambda: st.session_state.pop("exportacao", None),
    )
