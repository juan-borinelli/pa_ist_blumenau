"""UC11 · Emitir parecer técnico e aprovar resultado, ou devolver ao coordenador com observação."""

from login import cliente, exigir_permissao, usuario_logado

exigir_permissao("relatorio.aprovar")

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br, texto_literal  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import aprovacao as repo  # noqa: E402
from repositorio import conferencia as repo_conf  # noqa: E402
from telas import ROTULO_CONCLUSIVO, cliente_ponto, mostrar_vereditos  # noqa: E402

CAMPOS = {
    "status_relatorio": "situação",
    "parecer_conclusivo": "conclusão",
    "parecer_sugerido": "parecer sugerido",
    "parecer_final": "parecer final",
    "diagnostico": "diagnóstico",
    "recomendacao": "recomendação",
    "sugestao": "sugestão",
    "observacao_devolucao": "observação da devolução",
}
auth = usuario_logado()
assert auth is not None
sb = cliente()

st.title("Aprovação e parecer")
if aviso := st.session_state.pop("aviso_aprovacao", None):
    st.success(aviso)
    st.toast(aviso, icon=":material/check_circle:")


def _executar(acao, mensagem: str, contexto: str) -> None:
    try:
        acao()
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, contexto)
    else:
        st.session_state["aviso_aprovacao"] = mensagem
        st.rerun()


def _aprovados() -> None:
    try:
        aprovados = repo.aprovados_recentes(sb)
    except Exception as e:
        tratar_erro(e, "aprovacao.aprovados")
        return
    with st.expander(f"Aprovados recentemente ({len(aprovados)})"):
        for r in aprovados:
            st.write(
                f"- Amostra {r['amostra']['codigo_interno']} · {cliente_ponto(r['amostra'])} · "
                f"{ROTULO_CONCLUSIVO.get(r['parecer_conclusivo'], '')} · "
                f"por {(r.get('usuario') or {}).get('nome', '')} em {data_br(r['aprovado_em'], com_hora=True)}"
            )
        if not aprovados:
            st.write("Nenhum ainda.")


try:
    conferidos = repo_conf.relatorios_conferidos(sb)
except Exception as e:
    tratar_erro(e, "aprovacao.lista")
    st.stop()
if not conferidos:
    st.info("Nenhum relatório aguardando aprovação. Eles chegam quando o coordenador encaminha a conferência.")
    _aprovados()
    st.stop()

rotulos = {
    r["id_relatorio"]: f"Amostra {r['amostra']['codigo_interno']} · {cliente_ponto(r['amostra'])} · "
    f"{ROTULO_CONCLUSIVO.get(r['parecer_conclusivo'], '—')} · conferido por {(r.get('usuario') or {}).get('nome', '')}"
    for r in conferidos
}
id_relatorio = st.selectbox(
    f"Relatório ({len(conferidos)} aguardando)",
    list(rotulos),
    format_func=rotulos.__getitem__,
    key="aprovacao_relatorio",
)

try:
    dados = repo_conf.dados_do_relatorio(sb, id_relatorio)
    historico = repo.historico(sb, id_relatorio)
except ErroNegocio as e:
    st.error(str(e))
    st.stop()
except Exception as e:
    tratar_erro(e, "aprovacao.dados")
    st.stop()

rel, amostra = dados["relatorio"], dados["relatorio"]["amostra"]
st.caption(
    f"Amostra {texto_literal(amostra['codigo_interno'])} · {texto_literal(cliente_ponto(amostra))} · "
    f"coleta {data_br(amostra['data_hora_coleta'])} · legislações: "
    f"{texto_literal(', '.join(lg['legislacao']['nome_legislacao'] for lg in dados['legislacoes'])) or 'nenhuma'}"
)
if rel["conferido_por"] == auth["id"]:
    st.info("Você mesmo conferiu este relatório (a segregação conferente ≠ aprovador está desligada no MVP).")

st.subheader("Resultados e conformidade")
mostrar_vereditos(dados)

st.subheader("Parecer")
st.caption(f"Sugerido pela pipeline: {texto_literal(rel['parecer_sugerido']) or '—'}")
pode_mudar = repo.pode_mudar_parecer()
with st.form(f"aprovar_{id_relatorio}"):
    texto = st.text_area(
        "Parecer final",
        rel["parecer_final"] or rel["parecer_sugerido"] or "",
        height=120,
        disabled=not pode_mudar,
        help=None if pode_mudar else "Mudar o parecer exige a permissão parecer.alterar.",
    )
    opcoes = list(repo.CONCLUSOES)
    conclusivo = st.radio(
        "Conclusão",
        opcoes,
        opcoes.index(rel["parecer_conclusivo"]) if rel["parecer_conclusivo"] in opcoes else 2,
        format_func=ROTULO_CONCLUSIVO.__getitem__,
        horizontal=True,
    )
    with st.expander("Diagnóstico, recomendação e sugestão (opcional)"):
        textos = {
            "diagnostico": st.text_area("Diagnóstico", rel["diagnostico"] or ""),
            "recomendacao": st.text_area("Recomendação", rel["recomendacao"] or ""),
            "sugestao": st.text_area("Sugestão", rel["sugestao"] or ""),
        }
    st.caption("Ao aprovar, a amostra e seus resultados ficam imutáveis. Toda mudança fica no histórico.")
    if st.form_submit_button("Aprovar", type="primary", icon=":material/verified:"):
        _executar(
            lambda: repo.aprovar(sb, rel, texto, conclusivo, textos),
            f"Relatório da amostra {amostra['codigo_interno']} aprovado.",
            "aprovacao.aprovar",
        )

with st.form(f"devolver_{id_relatorio}", clear_on_submit=True):
    observacao = st.text_area("Devolver ao coordenador: o que precisa ser revisto", max_chars=500)
    if st.form_submit_button("Devolver para a conferência", icon=":material/undo:"):
        _executar(
            lambda: repo.devolver(sb, id_relatorio, observacao),
            f"Relatório da amostra {amostra['codigo_interno']} devolvido para a conferência.",
            "aprovacao.devolver",
        )

with st.expander(f"Histórico do relatório ({len(historico)})"):
    st.dataframe(
        pd.DataFrame(
            {
                "Quando": [data_br(h["quando"], com_hora=True) for h in historico],
                "Quem": [h["usuario"] for h in historico],
                "Campo": [CAMPOS.get(h["campo"], h["campo"].replace("_", " ")) for h in historico],
                "De": [h["valor_anterior"] or "" for h in historico],
                "Para": [h["valor_novo"] or "" for h in historico],
            }
        ),
        hide_index=True,
        width="stretch",
    )

st.divider()
_aprovados()
