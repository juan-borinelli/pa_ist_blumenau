"""UC06 · Conferir avaliação de conformidade: legislações do relatório, vereditos, parecer sugerido e encaminhamento."""

from login import cliente, exigir_permissao

exigir_permissao("relatorio.conferir")

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import clientes as repo_cad  # noqa: E402
from repositorio import conferencia as repo  # noqa: E402

ROTULO = {
    "atende": "atende",
    "nao_atende": "NÃO ATENDE",
    "inconclusivo": "inconclusivo",
    "nao_avaliavel": "não avaliável",
    "sem_criterio": "sem critério",
}
CONCLUSIVO = {"favoravel": "favorável", "desfavoravel": "desfavorável", "inconclusivo": "inconclusivo"}
sb = cliente()

st.title("Conferência")
if aviso := st.session_state.pop("aviso_conferencia", None):
    st.success(aviso)
    st.toast(aviso, icon=":material/check_circle:")  # o botão fica no fim da página; o toast aparece em qualquer ponto


def _executar(acao, mensagem: str, contexto: str) -> None:
    try:
        acao()
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, contexto)
    else:
        st.session_state["aviso_conferencia"] = mensagem
        st.rerun()


try:
    relatorios = repo.relatorios_em_conferencia(sb)
    conferidos = repo.relatorios_conferidos(sb)
except Exception as e:
    tratar_erro(e, "conferencia.lista")
    st.stop()


def _encaminhados() -> None:
    with st.expander(f"Encaminhados para aprovação ({len(conferidos)})"):
        if not conferidos:
            st.write("Nenhum aguardando o Gerente técnico.")
        for r in conferidos:
            st.write(
                f"- Amostra {r['amostra']['codigo_interno']} · {_cliente_ponto(r['amostra'])} · "
                f"parecer {CONCLUSIVO.get(r['parecer_conclusivo'], '—')} · conferido por "
                f"{(r.get('usuario') or {}).get('nome', '')} em {data_br(r['conferido_em'], com_hora=True)}"
            )
        st.caption("A aprovação e o parecer final são do Gerente técnico (UC11, próxima etapa).")


def _cliente_ponto(a: dict) -> str:
    p = a.get("ponto_coleta") or {}
    c = p.get("cliente") or {}
    return f"{c.get('nome_reduzido') or c.get('razao_social') or ''} · {p.get('nome_ponto', '')}"


if not relatorios:
    st.info("Nenhum relatório em conferência. Os relatórios nascem quando um lote é liberado.")
    _encaminhados()
    st.stop()

rotulos = {
    r["id_relatorio"]: f"Amostra {r['amostra']['codigo_interno']} · {_cliente_ponto(r['amostra'])} · "
    f"parecer {CONCLUSIVO.get(r['parecer_conclusivo'], 'não avaliado')}"
    for r in relatorios
}
id_relatorio = st.selectbox(
    f"Relatório ({len(relatorios)} em conferência)", list(rotulos), format_func=rotulos.__getitem__
)

try:
    dados = repo.dados_do_relatorio(sb, id_relatorio)
    legislacoes_cad = repo_cad.legislacoes(sb)
except ErroNegocio as e:
    st.error(str(e))
    st.stop()
except Exception as e:
    tratar_erro(e, "conferencia.dados")
    st.stop()

rel, amostra = dados["relatorio"], dados["relatorio"]["amostra"]
st.caption(
    f"Amostra {amostra['codigo_interno']} ({amostra['codigo_externo'] or 'sem código externo'}) · "
    f"{_cliente_ponto(amostra)} · coleta {data_br(amostra['data_hora_coleta']) or 'sem data'} · "
    f"origem {(amostra.get('origem_amostra') or {}).get('descricao') or 'não informada'}"
)

# ---------------- legislações ----------------
nome_leg = {lg["id_legislacao"]: lg["nome_legislacao"] for lg in legislacoes_cad if lg["ativo"]}
classes = {
    lg["id_legislacao"]: {c["id_classe"]: c["nome_classe"] for c in lg.get("classe_legislacao") or [] if c["ativo"]}
    for lg in legislacoes_cad
}
with st.expander("Legislações do relatório (até 3)", expanded=not dados["legislacoes"]):
    itens = []
    for ordem in range(3):
        antes = dados["legislacoes"][ordem] if ordem < len(dados["legislacoes"]) else {}
        c1, c2 = st.columns(2)
        ids_leg = [None, *nome_leg]
        id_leg = c1.selectbox(
            f"Legislação {ordem + 1}",
            ids_leg,
            ids_leg.index(antes.get("id_legislacao")) if antes.get("id_legislacao") in ids_leg else 0,
            format_func=lambda i: "—" if i is None else nome_leg[i],
            key=f"conf_leg_{id_relatorio}_{ordem}",
        )
        ids_cls = [None, *classes.get(id_leg, {})]
        id_cls = c2.selectbox(
            "Classe",
            ids_cls,
            ids_cls.index(antes.get("id_classe")) if antes.get("id_classe") in ids_cls else 0,
            format_func=lambda i, lg=id_leg: "Sem classe" if i is None else classes[lg][i],
            key=f"conf_cls_{id_relatorio}_{ordem}",
            disabled=id_leg is None,
        )
        if id_leg is not None:
            itens.append({"id_legislacao": id_leg, "id_classe": id_cls})
    c1, c2 = st.columns(2)
    if c1.button("Salvar legislações e reavaliar", type="primary"):
        _executar(
            lambda: repo.trocar_legislacoes(sb, id_relatorio, itens),
            "Legislações salvas e relatório reavaliado.",
            "conferencia.legislacoes",
        )
    if c2.button("Reavaliar sem mudar", help="Use depois de cadastrar critério, conversão ou revisar ensaio."):
        _executar(lambda: repo.avaliar_e_gravar(sb, id_relatorio), "Relatório reavaliado.", "conferencia.reavaliar")

# ---------------- vereditos ----------------
legs = dados["legislacoes"]
nome_da = {lg["id_legislacao"]: lg["legislacao"]["nome_legislacao"] for lg in legs}
av = {(a["id_resultado"], a["id_legislacao"]): a for a in dados["avaliacoes"]}
linhas = []
for r in dados["resultados"]:
    e = r["ensaio"]
    linha = {
        "Ensaio": f"{e['codigo_ensaio']} · {e['descricao_resumida'] or e['descricao']}",
        "Resultado": r["resultado_original"],
        "Unidade": (e.get("unidade_medida") or {}).get("sigla", ""),
    }
    for id_leg, nome in nome_da.items():
        a = av.get((r["id_resultado"], id_leg))
        linha[f"VMP · {nome}"] = ((a or {}).get("criterio_regulatorio") or {}).get("texto_vmp", "")
        linha[f"Situação · {nome}"] = ROTULO[a["status"]] if a else "—"
    linhas.append(linha)
tabela = pd.DataFrame(linhas)
colunas_situacao = [c for c in tabela.columns if c.startswith("Situação")]


def _cor(valor: str) -> str:
    if valor == ROTULO["nao_atende"]:
        return "color: #c62828; font-weight: bold"
    if valor in (ROTULO["inconclusivo"], ROTULO["nao_avaliavel"]):
        return "color: #e65100; font-weight: bold"
    return ""


st.subheader("Resultados e conformidade")
if not legs:
    st.warning("Este relatório não tem legislação. Escolha ao menos uma acima.")
elif not dados["avaliacoes"]:
    st.warning(
        "Nenhum resultado foi avaliado. Confira se os ensaios foram revisados no catálogo (UC10) e se há critério, "
        "e use 'Reavaliar sem mudar'."
    )
st.dataframe(
    tabela.style.map(_cor, subset=colunas_situacao) if colunas_situacao else tabela, hide_index=True, width="stretch"
)
st.caption("'—' = ensaio não avaliado (não analítico, ou ainda não revisado no catálogo).")

a_ver = [a for a in dados["avaliacoes"] if a["status"] in ("inconclusivo", "nao_avaliavel")]
if a_ver:
    nome_ensaio = {r["id_resultado"]: r["ensaio"]["codigo_ensaio"] for r in dados["resultados"]}
    st.markdown("**Itens que precisam ser vistos**")
    for a in a_ver:
        st.write(
            f"- Ensaio {nome_ensaio.get(a['id_resultado'], '')} · {nome_da.get(a['id_legislacao'], '')}: "
            f"{ROTULO[a['status']]}. {a['motivo'] or ''}"
        )

# ---------------- parecer e encaminhamento ----------------
st.subheader("Parecer sugerido")
st.write(rel["parecer_sugerido"] or "Ainda não avaliado.")
st.caption(
    f"Conclusão: {CONCLUSIVO.get(rel['parecer_conclusivo'], '—')}. O Gerente técnico define o texto final (UC11)."
)

revisado = True
if a_ver:
    revisado = st.checkbox(f"Revisei os {len(a_ver)} item(ns) inconclusivo(s) ou não avaliável(is)")
if st.button(
    "Encaminhar para aprovação",
    type="primary",
    disabled=not legs or not revisado or rel["parecer_sugerido"] is None,
    icon=":material/send:",
):
    _executar(
        lambda: repo.encaminhar_para_aprovacao(sb, id_relatorio),
        f"Relatório da amostra {amostra['codigo_interno']} encaminhado para aprovação.",
        "conferencia.encaminhar",
    )

st.divider()
_encaminhados()
