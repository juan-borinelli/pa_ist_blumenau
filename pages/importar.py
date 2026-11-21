"""UC02 · Importar lote de resultados: envio, prévia em memória e confirmação."""

from login import cliente, exigir_permissao

exigir_permissao("lote.importar")

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br, interpretacao  # noqa: E402
from pipeline.arquivo import ArquivoInvalido, hash_sha256  # noqa: E402
from pipeline.importacao import Previa, preparar_importacao  # noqa: E402
from pipeline.layouts import LayoutInvalido  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio.importacao import carregador_de_catalogo, gravar_lote, lotes_com_mesmo_arquivo  # noqa: E402

NOMES_LAYOUT = {"amostra_resultado": "Amostra × Resultado", "expedicao": "Expedição"}
NOMES_STATUS = {
    "valido": "válido",
    "sem_resultado": "sem resultado",
    "nao_reconhecido": "não reconhecido",
    "nao_analitico": "não analítico",
}

st.title("Importar resultados")
st.caption("Planilha exportada do UltraLIMS (.xlsx, até 10 MB). Nada é gravado antes da sua confirmação.")

if lote := st.session_state.pop("lote_gravado", None):
    st.success(f"Lote {lote} gravado e aguardando liberação. Trate as pendências antes de pedir a liberação.")
    st.page_link("pages/pendencias.py", label="Ir para pendências e vínculo", icon=":material/rule:")


def _recomecar() -> None:
    """Esquece a prévia e troca a chave do uploader (o widget volta vazio)."""
    st.session_state.pop("previa", None)
    st.session_state["envio"] = st.session_state.get("envio", 0) + 1


arquivo = st.file_uploader("Planilha do UltraLIMS", type=["xlsx"], key=f"arquivo_{st.session_state.get('envio', 0)}")
if arquivo is None:
    st.session_state.pop("previa", None)
    st.stop()

conteudo = arquivo.getvalue()
sb = cliente()
previa: Previa | None = st.session_state.get("previa")
if previa is None or previa.hash_sha256 != hash_sha256(conteudo):
    try:
        with st.spinner("Lendo e validando a planilha..."):
            previa = preparar_importacao(conteudo, arquivo.name, carregador_de_catalogo(sb))
    except (ArquivoInvalido, LayoutInvalido) as e:
        st.error(str(e))  # mensagens escritas por nós, sem dado do arquivo
        st.stop()
    except Exception as e:
        tratar_erro(e, "importacao.previa")
        st.stop()
    st.session_state["previa"] = previa
del conteudo

# ---------------- resumo ----------------
contagem = previa.contagem_status
c1, c2, c3, c4 = st.columns(4)
c1.metric("Layout", NOMES_LAYOUT[previa.layout])
c2.metric("Amostras", len(previa.amostras))
c3.metric("Resultados", len(previa.resultados))
c4.metric("Pendências bloqueantes", previa.bloqueantes)
st.caption(" · ".join(f"{NOMES_STATUS.get(s, s)}: {n}" for s, n in sorted(contagem.items())))

try:
    repetidos = lotes_com_mesmo_arquivo(sb, previa.hash_sha256)
except Exception as e:
    tratar_erro(e, "importacao.hash")
    repetidos = []
if repetidos:
    lista = ", ".join(f"lote {x['id_lote']} ({x['status_lote'].replace('_', ' ')})" for x in repetidos)
    st.warning(f"Este mesmo arquivo já foi importado antes: {lista}. Confira antes de confirmar.")
if previa.recusadas:
    st.warning(f"{len(previa.recusadas)} linha(s) da planilha não entram no lote. Veja a aba 'Recusadas'.")

# ---------------- detalhes ----------------
aba_amostras, aba_resultados, aba_pendencias, aba_recusadas, aba_avisos = st.tabs(
    [
        f"Amostras ({len(previa.amostras)})",
        f"Resultados ({len(previa.resultados)})",
        f"Pendências ({len(previa.pendencias)})",
        f"Recusadas ({len(previa.recusadas)})",
        f"Avisos ({len(previa.avisos)})",
    ]
)
with aba_amostras:
    a = previa.amostras
    st.dataframe(
        pd.DataFrame(
            {
                "Amostra": a["codigo_amostra"],
                "Código externo": a["codigo_externo"],
                "Ponto (UltraLIMS)": a["descricao_ponto"],
                "Coleta": a["data_coleta"].map(data_br),
                "Ponto sugerido": a["id_ponto_sugerido"].map(lambda i: "sim" if i is not None else ""),
            }
        ),
        hide_index=True,
        width="stretch",
    )
with aba_resultados:
    r = previa.resultados
    st.dataframe(
        pd.DataFrame(
            {
                "Amostra": r["codigo_amostra"],
                "Ensaio": r["codigo_ensaio"],
                "Descrição": r["descricao_ensaio"],
                "Valor original": r["resultado_original"],
                "Interpretação": [
                    interpretacao(o, v, t)
                    for o, v, t in zip(r["operador"], r["valor_numerico"], r["valor_texto"], strict=True)
                ],
                "Unidade": r["unidade_trabalho"],
                "Situação": r["status"].map(lambda s: NOMES_STATUS.get(s, s)),
            }
        ),
        hide_index=True,
        width="stretch",
    )
with aba_pendencias:
    st.dataframe(
        pd.DataFrame(
            {
                "Tipo": [p.tipo.replace("_", " ") for p in previa.pendencias],
                "Bloqueia": ["sim" if p.bloqueante else "não" for p in previa.pendencias],
                "Nível": [p.nivel_resolucao for p in previa.pendencias],
                "Mensagem": [p.mensagem for p in previa.pendencias],
            }
        ),
        hide_index=True,
        width="stretch",
    )
with aba_recusadas:
    st.dataframe(
        pd.DataFrame(
            {"Linha": [x.linha_planilha for x in previa.recusadas], "Motivo": [x.motivo for x in previa.recusadas]}
        ),
        hide_index=True,
        width="stretch",
    )
with aba_avisos:
    st.dataframe(
        pd.DataFrame(
            {
                "Amostra": [x.codigo_amostra or "" for x in previa.avisos],
                "Aviso": [x.mensagem for x in previa.avisos],
            }
        ),
        hide_index=True,
        width="stretch",
    )

# ---------------- confirmação ----------------
if previa.amostras.empty and not previa.pendencias:
    st.info("Nenhuma amostra para importar neste arquivo.")
    st.stop()
st.divider()
col_ok, col_cancelar = st.columns([1, 4])
if col_ok.button("Confirmar importação", type="primary", icon=":material/upload:"):
    try:
        with st.spinner("Gravando o lote..."):
            id_lote = gravar_lote(sb, previa)
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, "importacao.gravar")
    else:
        _recomecar()
        st.session_state["lote_gravado"] = id_lote
        st.rerun()
if col_cancelar.button("Cancelar"):
    _recomecar()
    st.rerun()
