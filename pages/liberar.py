"""UC05 · Liberar lote para conferência: segunda conferência do vínculo, liberação (A4) e avaliação (A5, A6)."""

from login import cliente, exigir_permissao

exigir_permissao("lote.liberar")

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br, texto_literal  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import conferencia as repo  # noqa: E402
from repositorio import pendencias as repo_pend  # noqa: E402

sb = cliente()
st.title("Liberar lote para conferência")
if aviso := st.session_state.pop("aviso_liberar", None):
    (st.warning if aviso.startswith("Atenção") else st.success)(aviso)

try:
    lotes = repo_pend.lotes_aguardando(sb)
except Exception as e:
    tratar_erro(e, "liberar.lotes")
    st.stop()
if not lotes:
    st.info("Nenhum lote aguardando liberação.")
    st.stop()

rotulos = {
    lote["id_lote"]: (
        f"Lote {lote['id_lote']} · {lote['nome_arquivo']} · {lote['qtd_amostras']} amostras · "
        f"{(lote.get('usuario') or {}).get('nome', '')} · {data_br(lote['criado_em'], com_hora=True)}"
    )
    for lote in lotes
}
id_lote = st.selectbox("Lote", list(rotulos), format_func=rotulos.__getitem__, key="liberar_lote")

try:
    amostras = repo_pend.amostras_do_lote(sb, id_lote)
    pendencias = repo_pend.pendencias_do_lote(sb, id_lote)
    incompletas = repo.amostras_incompletas(sb, [a["id_amostra"] for a in amostras])
except Exception as e:
    tratar_erro(e, "liberar.carregar")
    st.stop()

bloqueantes = [p for p in pendencias if p["bloqueante"]]
entram = [a for a in amostras if a["id_ponto_coleta"] and a["id_amostra"] not in incompletas]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Amostras", len(amostras))
c2.metric("Entram em conferência", len(entram))
c3.metric("Incompletas", len(incompletas))
c4.metric("Pendências bloqueantes", len(bloqueantes))

st.subheader("Amostra → cliente → ponto")
st.caption("Segunda conferência do vínculo feito pelo técnico. O ponto define as legislações aplicadas (A4).")


def _cliente(a: dict) -> str:
    c = (a.get("ponto_coleta") or {}).get("cliente") or {}
    return c.get("nome_reduzido") or c.get("razao_social") or ""


st.dataframe(
    pd.DataFrame(
        {
            "Amostra": [a["codigo_interno"] for a in amostras],
            "Ponto (UltraLIMS)": [a["descricao_ponto_origem"] or "" for a in amostras],
            "Cliente": [_cliente(a) for a in amostras],
            "Ponto vinculado": [(a.get("ponto_coleta") or {}).get("nome_ponto", "") for a in amostras],
            "Vínculo": [(a["vinculo_tipo"] or "").replace("_", " ") for a in amostras],
            "Coleta": [data_br(a["data_hora_coleta"]) for a in amostras],
            "Entra em conferência": [
                "não: incompleta"
                if a["id_amostra"] in incompletas
                else ("não: sem ponto" if not a["id_ponto_coleta"] else "sim")
                for a in amostras
            ],
        }
    ),
    hide_index=True,
    width="stretch",
)
if incompletas:
    st.caption(
        "Amostras incompletas (sem resultado ou valor não reconhecido) ficam no lote e entram quando forem "
        "reimportadas com todos os resultados."
    )

if bloqueantes:
    st.error(f"{len(bloqueantes)} pendência(s) bloqueante(s) em aberto. O técnico trata em 'Pendências e vínculo'.")
    with st.expander("Ver pendências bloqueantes"):
        for p in bloqueantes:
            st.write(f"- {texto_literal(p['mensagem'])} (nível {p['nivel_resolucao']})")

st.divider()
col_lib, col_rej = st.columns(2)
with col_lib:
    st.markdown("**Liberar**")
    st.caption("Cria um relatório por amostra completa, aplica as legislações padrão do ponto e avalia.")
    if st.button(
        "Liberar lote",
        type="primary",
        disabled=bool(bloqueantes) or not entram,
        icon=":material/check:",
        key=f"liberar_{id_lote}",
    ):
        try:
            with st.spinner("Liberando e avaliando..."):
                criados, falhas = repo.liberar(sb, id_lote)
        except ErroNegocio as e:
            st.error(str(e))
        except Exception as e:
            tratar_erro(e, "liberar.liberar")
        else:
            if falhas:
                st.session_state["aviso_liberar"] = (
                    f"Atenção: lote {id_lote} liberado com {criados} relatório(s), mas {len(falhas)} não puderam ser "
                    "avaliados agora. Use 'Reavaliar' na conferência."
                )
            else:
                st.session_state["aviso_liberar"] = (
                    f"Lote {id_lote} liberado: {criados} relatório(s) avaliado(s) e em conferência."
                )
            st.rerun()
with col_rej, st.form(f"rejeitar_lote_{id_lote}", clear_on_submit=True):
    st.markdown("**Rejeitar**")
    motivo = st.text_area("Motivo (volta para o técnico)", max_chars=500)
    if st.form_submit_button("Rejeitar lote"):
        try:
            repo.rejeitar(sb, id_lote, motivo)
        except ErroNegocio as e:
            st.error(str(e))
        except Exception as e:
            tratar_erro(e, "liberar.rejeitar")
        else:
            st.session_state["aviso_liberar"] = f"Lote {id_lote} rejeitado. As amostras podem ser reimportadas."
            st.rerun()
