"""UC06 · Conferir avaliação de conformidade: legislações do relatório, vereditos, parecer sugerido e encaminhamento."""

from login import cliente, exigir_permissao

exigir_permissao("relatorio.conferir")

from decimal import Decimal  # noqa: E402

import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br, numero_br, numero_calculado_br, texto_literal  # noqa: E402
from pipeline.correlacao import ResultadoCorrelacao, checar  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import clientes as repo_cad  # noqa: E402
from repositorio import conferencia as repo  # noqa: E402
from repositorio import historico as repo_hist  # noqa: E402
from telas import ROTULO_CONCLUSIVO as CONCLUSIVO  # noqa: E402
from telas import cliente_ponto as _cliente_ponto  # noqa: E402
from telas import mostrar_vereditos  # noqa: E402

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
    f"Relatório ({len(relatorios)} em conferência)",
    list(rotulos),
    format_func=rotulos.__getitem__,
    key="conferencia_relatorio",
)

try:
    dados = repo.dados_do_relatorio(sb, id_relatorio)
    legislacoes_cad = repo_cad.legislacoes(sb)
    regras = repo_hist.regras_correlacao(sb)
except ErroNegocio as e:
    st.error(str(e))
    st.stop()
except Exception as e:
    tratar_erro(e, "conferencia.dados")
    st.stop()

rel, amostra = dados["relatorio"], dados["relatorio"]["amostra"]
st.caption(
    f"Amostra {texto_literal(amostra['codigo_interno'])} "
    f"({texto_literal(amostra['codigo_externo'] or 'sem código externo')}) · "
    f"{texto_literal(_cliente_ponto(amostra))} · coleta {data_br(amostra['data_hora_coleta']) or 'sem data'} · "
    f"origem {texto_literal((amostra.get('origem_amostra') or {}).get('descricao') or 'não informada')}"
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
st.subheader("Resultados e conformidade")
if not legs:
    st.warning("Este relatório não tem legislação. Escolha ao menos uma acima.")
elif not dados["avaliacoes"]:
    st.warning(
        "Nenhum resultado foi avaliado. Confira se os ensaios foram revisados no catálogo (UC10) e se há critério, "
        "e use 'Reavaliar sem mudar'."
    )
a_ver = mostrar_vereditos(dados)
if rel.get("observacao_devolucao"):
    st.warning(f"Devolvido pelo Gerente técnico: {texto_literal(rel['observacao_devolucao'])}")

# ---------------- A7 · alertas de desvio ----------------
codigo_ensaio = {r["id_resultado"]: r["ensaio"]["codigo_ensaio"] for r in dados["resultados"]}
if dados["alertas"]:
    st.markdown("**Alertas de desvio histórico**")
    st.caption("Resultado acima de média + k × desvio padrão do histórico do ponto. Registre a ciência.")
for alerta in dados["alertas"]:
    valor_alerta = Decimal(str(alerta["valor"]))
    texto = (
        f"Ensaio {texto_literal(codigo_ensaio.get(alerta['id_resultado'], ''))}: {numero_br(valor_alerta)} acima do "
        f"limite de alerta {numero_calculado_br(Decimal(str(alerta['limite_alerta'])), valor_alerta)} (média "
        f"{numero_calculado_br(Decimal(str(alerta['media'])), valor_alerta)}, {alerta['n_historico']} resultados; "
        f"{alerta['regra']})"
    )
    if alerta["status_alerta"] == "ciente":
        ciente = data_br(alerta["ciente_em"], com_hora=True)
        st.info(f"{texto} · ciente em {ciente}. {texto_literal(alerta['observacao'])}")
        continue
    st.warning(texto)
    with st.form(f"ciencia_{alerta['id_alerta']}", clear_on_submit=True):
        obs = st.text_input("Observação (opcional)", max_chars=500)
        if st.form_submit_button("Registrar ciência"):
            _executar(
                lambda a=alerta, o=obs: repo_hist.registrar_ciencia(sb, a["id_alerta"], o),
                "Ciência do alerta registrada.",
                "conferencia.ciencia",
            )

# ---------------- A8 · correlação ----------------
correlacoes = checar(
    [
        ResultadoCorrelacao(
            r["ensaio"].get("analito"),
            r["ensaio"]["descricao_resumida"] or r["ensaio"]["descricao"],
            r["operador_resultado"],
            None if r["valor_numerico"] is None else Decimal(str(r["valor_numerico"])),
            r["id_unidade"] or r["ensaio"]["id_unidade"],
        )
        for r in dados["resultados"]
        if r["status_resultado"] == "valido"
    ],
    regras,
)
if correlacoes:
    st.markdown("**Correlação entre ensaios** (aviso; não muda a conformidade)")
    for aviso_corr in correlacoes:
        st.warning(texto_literal(aviso_corr))

# ---------------- parecer e encaminhamento ----------------
st.subheader("Parecer sugerido")
st.write(texto_literal(rel["parecer_sugerido"]) or "Ainda não avaliado.")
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
    key=f"encaminhar_{id_relatorio}",
):
    _executar(
        lambda: repo.encaminhar_para_aprovacao(sb, id_relatorio),
        f"Relatório da amostra {amostra['codigo_interno']} encaminhado para aprovação.",
        "conferencia.encaminhar",
    )

st.divider()
_encaminhados()
