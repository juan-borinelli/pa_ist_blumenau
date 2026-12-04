"""UC08 · Analisar histórico e tendência de um ponto + analito (limites legais e faixa de alerta no gráfico)."""

from login import cliente, exigir_permissao

exigir_permissao("historico.analisar")

from collections import Counter  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402
from decimal import Decimal  # noqa: E402

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br, numero_br, numero_calculado_br  # noqa: E402
from pipeline.historico import faixa_de_alerta, pontos_do_grafico, serie_para_estatistica, tendencia  # noqa: E402
from repositorio import clientes as repo_cad  # noqa: E402
from repositorio import historico as repo  # noqa: E402

sb = cliente()
st.title("Histórico e tendência")
st.caption(
    "Mesmo ponto e mesmo analito (junta códigos diferentes do mesmo parâmetro). Só resultados '=' de amostras "
    "aprovadas entram na faixa de alerta e na tendência; as que ainda estão em conferência aparecem no gráfico "
    "como ponto vazado. Amostras ainda não liberadas ficam de fora."
)

try:
    pontos = [p for p in repo_cad.pontos(sb) if p["ativo"]]
    clientes = {c["id_cliente"]: c["nome_reduzido"] or c["razao_social"] for c in repo_cad.clientes(sb)}
    analitos = repo.analitos(sb)
    params = repo.parametros(sb)
except Exception as e:
    tratar_erro(e, "historico.cadastros")
    st.stop()
if not pontos or not analitos:
    st.info("É preciso ter pontos de coleta e ensaios com analito revisados no catálogo (UC10).")
    st.stop()

nome_ponto = {p["id_ponto_coleta"]: f"{clientes.get(p['id_cliente'], '')} · {p['nome_ponto']}" for p in pontos}
c1, c2, c3 = st.columns([2, 2, 1])
id_ponto = c1.selectbox("Ponto", list(nome_ponto), format_func=nome_ponto.__getitem__)
analito = c2.selectbox("Analito", analitos)
meses = c3.number_input("Meses", 1, 60, params.meses)

try:
    linhas = repo.historico(sb, id_ponto, analito, datetime.now(repo.FUSO) + timedelta(days=1), int(meses))
    limites = repo.limites_do_analito(sb, id_ponto, analito)
except Exception as e:
    tratar_erro(e, "historico.dados")
    st.stop()
if not linhas:
    st.info("Nenhum resultado desse analito nesse ponto no período.")
    st.stop()

unidades = Counter(h["unidade"] for h in linhas)
unidade = unidades.most_common(1)[0][0]
if len(unidades) > 1:
    st.warning(
        f"Há resultados em unidades diferentes ({', '.join(map(str, unidades))}). O gráfico mostra só {unidade}."
    )

st.dataframe(
    pd.DataFrame(
        {
            "Coleta": [data_br(h["data_hora_coleta"]) for h in linhas],
            "Amostra": [h["codigo_amostra"] for h in linhas],
            "Resultado": [
                f"{'' if h['operador'] == '=' else h['operador'] + ' '}{numero_br(Decimal(str(h['valor'])))}"
                for h in linhas
            ],
            "Unidade": [h["unidade"] or "" for h in linhas],
            "Situação": ["aprovada" if h["aprovada"] else "ainda não aprovada" for h in linhas],
        }
    ),
    hide_index=True,
    width="stretch",
)

pontos_historico = [p for p, h in zip(repo.pontos_historico(linhas), linhas, strict=True) if h["unidade"] == unidade]
grafico = pontos_do_grafico(pontos_historico)
if not grafico:
    st.info("Sem resultados '=' para desenhar (só valores abaixo do LQ ou acima do limite de medição).")
    st.stop()
serie = serie_para_estatistica(pontos_historico)

dados = pd.DataFrame(
    {
        "Coleta": [pd.Timestamp(d) for d, _, _ in grafico],
        "Valor": [float(v) for _, v, _ in grafico],
        "Situação": ["aprovada" if aprovada else "ainda não aprovada" for _, _, aprovada in grafico],
    }
)
eixos = {
    "x": alt.X("Coleta:T", title="Coleta", axis=alt.Axis(format="%d/%m/%Y")),
    "y": alt.Y("Valor:Q", title=unidade),
    "tooltip": [alt.Tooltip("Coleta:T", format="%d/%m/%Y"), "Valor:Q", "Situação:N"],
}
base = alt.Chart(dados).encode(**eixos)
camadas = [
    base.mark_line(color="#1565c0"),
    base.transform_filter(alt.datum["Situação"] == "aprovada").mark_point(filled=True, size=60, color="#1565c0"),
    base.transform_filter(alt.datum["Situação"] != "aprovada").mark_point(
        filled=False, size=60, color="#1565c0", strokeWidth=2
    ),
]
limites_unidade = [c for c in limites if c["valor_max_permitido"] is not None]
for c in limites_unidade:
    camadas.append(
        alt.Chart(
            pd.DataFrame({"y": [float(c["valor_max_permitido"])], "rotulo": [f"{c['legislacao']}: {c['texto_vmp']}"]})
        )
        .mark_rule(color="#c62828", strokeDash=[6, 3])
        .encode(y="y:Q", tooltip="rotulo:N")
    )
faixa = faixa_de_alerta([v for _, v in serie][-params.maximo :], params.k)  # os mais recentes
if faixa:
    media, dp, limite_alerta = faixa
    camadas.append(
        alt.Chart(pd.DataFrame({"y": [float(limite_alerta)], "rotulo": ["faixa de alerta (média + k × dp)"]}))
        .mark_rule(color="#e65100")
        .encode(y="y:Q", tooltip="rotulo:N")
    )
st.altair_chart(alt.layer(*camadas), width="stretch")
legenda = ["ponto cheio: aprovada · ponto vazado: ainda não aprovada (fora da faixa e da tendência)"]
if limites_unidade:
    legenda.append("linha vermelha tracejada: limite legal das legislações padrão do ponto")
if faixa:
    legenda.append(
        f"linha laranja: faixa de alerta {numero_calculado_br(limite_alerta, serie[-1][1])} "
        f"(média {numero_calculado_br(media, serie[-1][1])}, k = {numero_br(params.k)}, "
        f"últimos {min(len(serie), params.maximo)} resultados aprovados)"
    )
else:
    legenda.append("sem faixa de alerta: são necessários 2 ou mais resultados aprovados")
st.caption(" · ".join(legenda))

limite_max = min((Decimal(str(c["valor_max_permitido"])) for c in limites_unidade), default=None)
t = tendencia(serie, limite_max, datetime.now(repo.FUSO).date())
if t is None:
    st.caption("Tendência: são necessárias 5 ou mais medições aprovadas em dias diferentes.")
elif t.alerta:
    st.error(
        f"Tendência de alta: o limite {numero_br(limite_max)} pode ser cruzado por volta de "
        f"{t.cruza_limite_em:%d/%m/%Y}."
    )
else:
    sentido = "alta" if t.inclinacao_por_dia > 0 else "queda" if t.inclinacao_por_dia < 0 else "estável"
    st.caption(f"Tendência: {sentido}; sem cruzamento do limite previsto nos próximos 90 dias.")
