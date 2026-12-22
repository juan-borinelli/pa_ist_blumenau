"""UC04 · Consultar amostras, resultados e alertas (todos os cargos)."""

from login import cliente, exigir_permissao

exigir_permissao("amostra.ver")

from datetime import date, timedelta  # noqa: E402
from decimal import Decimal  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br, numero_br, numero_calculado_br, texto_literal  # noqa: E402
from repositorio import clientes as repo_cad  # noqa: E402
from repositorio import consulta as repo  # noqa: E402
from telas import ROTULO_CONCLUSIVO, cliente_ponto, mostrar_vereditos  # noqa: E402

SITUACAO = {
    "importada": "importada",
    "em_conferencia": "em conferência",
    "conferida": "conferida",
    "aprovada": "aprovada",
    "cancelada": "cancelada",
}
sb = cliente()
st.title("Consultar amostras")

try:
    clientes = repo_cad.clientes(sb)
    pontos = repo_cad.pontos(sb)
except Exception as e:
    tratar_erro(e, "consulta.cadastros")
    st.stop()
nome_cliente = {c["id_cliente"]: c["nome_reduzido"] or c["razao_social"] for c in clientes}

with st.form("filtros_consulta"):
    c1, c2, c3 = st.columns([1, 1, 1])
    codigo = c1.text_input("Código da amostra", placeholder="118420/2025")
    id_cliente = c2.selectbox(
        "Cliente", [None, *nome_cliente], format_func=lambda i: "Todos" if i is None else nome_cliente[i]
    )
    situacoes = c3.multiselect("Situação", list(SITUACAO), format_func=SITUACAO.__getitem__)
    c4, c5, c6 = st.columns(3)
    hoje = date.today()
    inicio = c4.date_input("Coleta de", hoje - timedelta(days=180), format="DD/MM/YYYY")
    fim = c5.date_input("até", hoje, format="DD/MM/YYYY")
    sem_periodo = c6.checkbox("Ignorar período", help="Útil para achar uma amostra pelo código, de qualquer data.")
    st.form_submit_button("Buscar", type="primary", icon=":material/search:")

pontos_cliente = [p for p in pontos if id_cliente is None or p["id_cliente"] == id_cliente]
nome_ponto = {p["id_ponto_coleta"]: p["nome_ponto"] for p in pontos_cliente}
id_ponto = st.selectbox("Ponto", [None, *nome_ponto], format_func=lambda i: "Todos" if i is None else nome_ponto[i])

try:
    amostras = repo.buscar(
        sb,
        codigo=codigo,
        id_ponto=id_ponto,
        ids_ponto_do_cliente=None if id_cliente is None else list(nome_ponto),
        inicio=None if sem_periodo else inicio,
        fim=None if sem_periodo else fim,
        situacoes=situacoes,
    )
except Exception as e:
    tratar_erro(e, "consulta.buscar")
    st.stop()

st.caption(f"{len(amostras)} amostra(s)" + (f" (limite de {repo.LIMITE})" if len(amostras) >= repo.LIMITE else ""))
if not amostras:
    st.info("Nenhuma amostra com esses filtros.")
    st.stop()

sel = st.dataframe(
    pd.DataFrame(
        {
            "Amostra": [a["codigo_interno"] for a in amostras],
            "Código externo": [a["codigo_externo"] or "" for a in amostras],
            "Cliente · ponto": [cliente_ponto(a) if a.get("ponto_coleta") else "sem vínculo" for a in amostras],
            "Coleta": [data_br(a["data_hora_coleta"]) for a in amostras],
            "Situação": [SITUACAO.get(a["status_amostra"], a["status_amostra"]) for a in amostras],
            "Lote": [a["id_lote"] for a in amostras],
        }
    ),
    hide_index=True,
    width="stretch",
    on_select="rerun",
    selection_mode="single-row",
    key="tab_consulta",
)
if not sel.selection.rows:
    st.caption("Selecione uma amostra para ver resultados, conformidade e parecer.")
    st.stop()

amostra = amostras[sel.selection.rows[0]]
try:
    dados = repo.detalhe(sb, amostra["id_amostra"])
except Exception as e:
    tratar_erro(e, "consulta.detalhe")
    st.stop()

st.subheader(f"Amostra {texto_literal(amostra['codigo_interno'])}")
st.caption(
    f"{texto_literal(cliente_ponto(amostra)) if amostra.get('ponto_coleta') else 'sem vínculo'} · coleta "
    f"{data_br(amostra['data_hora_coleta']) or 'sem data'} · {SITUACAO.get(amostra['status_amostra'], '')}"
)
mostrar_vereditos(dados)

if dados["alertas"]:
    codigo_ensaio = {r["id_resultado"]: r["ensaio"]["codigo_ensaio"] for r in dados["resultados"]}
    st.markdown("**Alertas de desvio histórico**")
    for a in dados["alertas"]:
        valor_alerta = Decimal(str(a["valor"]))
        st.warning(
            f"Ensaio {texto_literal(codigo_ensaio.get(a['id_resultado'], ''))}: {numero_br(valor_alerta)} acima do "
            f"limite de alerta {numero_calculado_br(Decimal(str(a['limite_alerta'])), valor_alerta)} (média "
            f"{numero_calculado_br(Decimal(str(a['media'])), valor_alerta)}, {a['n_historico']} resultados) · "
            f"{a['status_alerta']}"
        )

rel = dados["relatorio"]
st.markdown("**Parecer**")
if rel is None:
    st.write("Ainda não há relatório: a amostra não foi liberada para conferência.")
elif rel["status_relatorio"] == "aprovado":
    st.write(texto_literal(rel["parecer_final"] or rel["parecer_sugerido"]))
    st.caption(f"Aprovado · conclusão {ROTULO_CONCLUSIVO.get(rel['parecer_conclusivo'], '—')}")
else:
    st.write(texto_literal(rel["parecer_sugerido"]) or "Ainda não avaliado.")
    st.caption("Parecer sugerido pela pipeline, ainda não aprovado pelo Gerente técnico.")
