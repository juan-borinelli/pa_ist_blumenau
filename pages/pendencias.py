"""UC03 · Tratar pendências da importação: painel de vínculo amostra → cliente/ponto e demais pendências."""

from login import cliente, exigir_permissao, usuario_logado

exigir_permissao("lote.importar")

from collections import defaultdict  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br  # noqa: E402
from pipeline.vinculo import sugerir_ponto  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import pendencias as repo  # noqa: E402
from telas import chave_lista  # noqa: E402

auth = usuario_logado()
assert auth is not None
sb = cliente()

st.title("Pendências e vínculo")
if aviso := st.session_state.pop("aviso_pendencias", None):
    st.success(aviso)

try:
    lotes = repo.lotes_aguardando(sb)
except Exception as e:
    tratar_erro(e, "pendencias.lotes")
    st.stop()
if not lotes:
    st.info("Nenhum lote aguardando liberação.")
    st.page_link("pages/importar.py", label="Importar resultados", icon=":material/upload:")
    st.stop()

rotulos = {
    lote["id_lote"]: (
        f"Lote {lote['id_lote']} · {lote['nome_arquivo']} · {lote['qtd_amostras']} amostras · "
        f"{data_br(lote['criado_em'], com_hora=True)} · {(lote.get('usuario') or {}).get('nome', '')}"
    )
    for lote in lotes
}
id_lote = st.selectbox("Lote", list(rotulos), format_func=rotulos.__getitem__, key="pendencias_lote")
lote = next(x for x in lotes if x["id_lote"] == id_lote)


def _executar(acao, mensagem, contexto: str) -> None:
    """`mensagem` é texto ou função do resultado da ação."""
    try:
        resultado = acao()
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, contexto)
    else:
        st.session_state["aviso_pendencias"] = mensagem(resultado) if callable(mensagem) else mensagem
        st.rerun()


def _msg_vinculo(resultados: list[tuple[int, int | None]]) -> str:
    vinculadas = sum(q for q, _ in resultados)
    texto = f"{vinculadas} amostra(s) vinculada(s)."
    if any(c is None for _, c in resultados):
        return texto + " Não foi possível conferir as coordenadas da coleta; avise o suporte."
    if coordenadas := sum(c or 0 for _, c in resultados):
        return texto + f" {coordenadas} coleta(s) com coordenada divergente do ponto (pendência para o coordenador)."
    return texto


try:
    amostras = repo.amostras_do_lote(sb, id_lote)
    pendencias = repo.pendencias_do_lote(sb, id_lote)
    pontos = repo.pontos_ativos(sb)
    aliases = repo.aliases_ponto(sb)
except Exception as e:
    tratar_erro(e, "pendencias.carregar")
    st.stop()

bloqueantes = sum(p["bloqueante"] for p in pendencias)
c1, c2, c3 = st.columns(3)
c1.metric("Amostras", len(amostras))
c2.metric("Sem ponto", sum(a["id_ponto_coleta"] is None for a in amostras))
c3.metric("Pendências bloqueantes", bloqueantes)
if bloqueantes == 0:
    st.success("Sem pendências bloqueantes: o lote pode ser liberado pelo coordenador.")

nome_ponto = {
    p["id_ponto_coleta"]: f"{(p.get('cliente') or {}).get('nome_reduzido') or p['cliente']['razao_social']} · "
    f"{p['nome_ponto']}" + (f" ({p['codigo_ponto']})" if p.get("codigo_ponto") else "")
    for p in pontos
}

# ---------------- painel de vínculo ----------------
st.subheader("Vínculo amostra → cliente e ponto")
sem_ponto = [a for a in amostras if a["id_ponto_coleta"] is None and a["status_amostra"] == "importada"]
sugestoes = {
    a["id_amostra"]: s
    for a in sem_ponto
    if (s := sugerir_ponto(a.get("descricao_ponto_origem"), aliases)) is not None and s in nome_ponto
}
if sugestoes:
    st.info(
        f"{len(sugestoes)} amostra(s) têm ponto sugerido por vínculos anteriores. A sugestão só vale se confirmada."
    )
    if st.button(f"Confirmar as {len(sugestoes)} sugestões", icon=":material/done_all:", key=f"sugestoes_{id_lote}"):
        por_ponto: dict[int, list] = defaultdict(list)
        for a in sem_ponto:
            if a["id_amostra"] in sugestoes:
                por_ponto[sugestoes[a["id_amostra"]]].append(a)
        _executar(
            lambda: [repo.vincular(sb, lista, ponto, "sugestao_confirmada") for ponto, lista in por_ponto.items()],
            _msg_vinculo,
            "pendencias.sugestoes",
        )

tabela = pd.DataFrame(
    {
        "Amostra": [a["codigo_interno"] for a in amostras],
        "Código externo": [a["codigo_externo"] or "" for a in amostras],
        "Ponto (UltraLIMS)": [a["descricao_ponto_origem"] or "" for a in amostras],
        "Coleta": [data_br(a["data_hora_coleta"]) for a in amostras],
        "Ponto vinculado": [nome_ponto.get(a["id_ponto_coleta"], "") for a in amostras],
        "Sugestão": [nome_ponto.get(sugestoes.get(a["id_amostra"]), "") for a in amostras],
    }
)
selecao = st.dataframe(
    tabela,
    hide_index=True,
    width="stretch",
    on_select="rerun",
    selection_mode="multi-row",
    key=chave_lista("tabela_vinculo", [a["id_amostra"] for a in amostras]),
)
escolhidas = [amostras[i] for i in selecao.selection.rows if amostras[i]["status_amostra"] == "importada"]

if not pontos:
    st.warning("Nenhum ponto de coleta cadastrado. Um coordenador cadastra clientes e pontos (UC09).")
else:
    clientes = sorted({nome_ponto[p["id_ponto_coleta"]].split(" · ")[0] for p in pontos})
    col_cli, col_ponto = st.columns(2)
    cli = col_cli.selectbox("Cliente", clientes, key="vinculo_cliente")
    opcoes = [p["id_ponto_coleta"] for p in pontos if nome_ponto[p["id_ponto_coleta"]].split(" · ")[0] == cli]
    ponto = col_ponto.selectbox("Ponto de coleta", opcoes, format_func=nome_ponto.__getitem__, key="vinculo_ponto")
    if st.button(
        f"Vincular {len(escolhidas)} amostra(s) selecionada(s)",
        type="primary",
        disabled=not escolhidas or ponto is None,
        icon=":material/link:",
        key=f"vincular_{id_lote}",
    ):
        _executar(
            lambda: [repo.vincular(sb, escolhidas, ponto, "manual")],
            _msg_vinculo,
            "pendencias.vincular",
        )
    st.caption("Selecione as linhas na tabela (clique na caixa à esquerda). O ponto só muda antes da liberação.")

# ---------------- outras pendências ----------------
st.subheader("Outras pendências")
outras = [p for p in pendencias if p["tipo"] != "amostra_sem_ponto"]
if not outras:
    st.write("Nenhuma.")
else:
    codigo_amostra = {a["id_amostra"]: a["codigo_interno"] for a in amostras}
    st.dataframe(
        pd.DataFrame(
            {
                "Nº": [p["id_pendencia"] for p in outras],
                "Tipo": [p["tipo"].replace("_", " ") for p in outras],
                "Amostra": [codigo_amostra.get(p["id_amostra"], "") for p in outras],
                "Mensagem": [p["mensagem"] for p in outras],
                "Bloqueia": ["sim" if p["bloqueante"] else "não" for p in outras],
                "Nível": [p["nivel_resolucao"] for p in outras],
            }
        ),
        hide_index=True,
        width="stretch",
    )
    minhas = [p for p in outras if p["nivel_resolucao"] <= auth["nivel"]]
    if len(minhas) < len(outras):
        st.caption(f"{len(outras) - len(minhas)} pendência(s) exigem cargo de nível maior que o seu.")
    if minhas:
        with st.form(f"resolver_pendencia_{id_lote}", clear_on_submit=True):
            escolha = st.selectbox(
                "Pendência", [p["id_pendencia"] for p in minhas],
                format_func=lambda i: next(f"Nº {i} · {p['mensagem']}" for p in minhas if p["id_pendencia"] == i),
            )  # fmt: skip
            resolucao = st.text_area("Como foi resolvida", max_chars=500)
            if st.form_submit_button("Marcar como resolvida"):
                if not resolucao.strip():
                    st.error("Descreva a resolução.")
                else:
                    _executar(
                        lambda: repo.resolver(sb, escolha, resolucao),
                        f"Pendência {escolha} resolvida.",
                        "pendencias.resolver",
                    )

# ---------------- cancelar ----------------
if lote["id_usuario"] == auth["id"] or "lote.liberar" in auth["permissoes"]:
    with st.expander("Cancelar este lote"):
        st.write("O lote deixa de existir para liberação. As amostras podem ser importadas de novo depois.")
        if st.button("Cancelar lote", icon=":material/delete:", key=f"cancelar_{id_lote}"):
            _executar(lambda: repo.cancelar_lote(sb, id_lote), f"Lote {id_lote} cancelado.", "pendencias.cancelar")
