"""UC10 · Manter catálogo técnico: ensaios, unidades e apelidos, matrizes e origens, células."""

from login import cliente, exigir_permissao

exigir_permissao("cadastro.catalogo")

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import texto_literal  # noqa: E402
from pipeline.catalogo import CATEGORIAS, RevisaoEnsaio, normalizar_analito  # noqa: E402
from pipeline.unidades import chave_unidade  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import catalogo as repo  # noqa: E402
from telas import chave_lista  # noqa: E402

NOMES_CATEGORIA = {
    "analitico": "analítico",
    "controle_qualidade": "controle de qualidade",
    "administrativo": "administrativo",
    "metadado_campo": "metadado de campo",
}
sb = cliente()

st.title("Catálogo técnico")
if aviso := st.session_state.pop("aviso_catalogo", None):
    st.success(aviso)


def _executar(acao, mensagem: str, contexto: str, limpar: str | None = None) -> None:
    """limpar: chave de uma tabela cuja seleção deixa de valer depois de gravar (a linha pode sair da lista)."""
    try:
        resultado = acao()
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, contexto)
    else:
        st.session_state["aviso_catalogo"] = mensagem.replace(
            "{resultado}", str(resultado)
        )  # texto digitado pode ter {}
        if limpar:
            st.session_state.pop(limpar, None)
        st.rerun()


try:
    ensaios = repo.ensaios(sb)
    pendentes = repo.pendencias_por_ensaio(sb)
    unidades = repo.unidades(sb)
    apelidos = repo.apelidos(sb)
    celulas = repo.celulas(sb)
    matrizes = repo.matrizes(sb)
    origens = repo.origens(sb)
except Exception as e:
    tratar_erro(e, "catalogo.carregar")
    st.stop()

sigla_unidade = {u["id_unidade"]: u["sigla"] for u in unidades}
sigla_celula = {c["id_celula"]: c["sigla"] for c in celulas}
aba_ensaios, aba_unidades, aba_matrizes, aba_celulas = st.tabs(
    ["Ensaios", "Unidades e apelidos", "Matrizes e origens", "Células"]
)

# ---------------- ensaios ----------------
with aba_ensaios:
    n_revisar = sum(e["situacao_cadastro"] == "pendente_revisao" for e in ensaios)
    st.caption(
        f"{len(ensaios)} ensaios · {n_revisar} a revisar · "
        f"{sum(pendentes.values())} pendência(s) de ensaio desconhecido em aberto"
    )
    col_filtro, col_busca = st.columns([1, 2])
    filtro = col_filtro.radio("Mostrar", ["A revisar", "Todos"], horizontal=True, key="cat_filtro")
    busca = col_busca.text_input("Buscar por código, descrição ou analito", key="cat_busca").strip().lower()
    visiveis = [
        e
        for e in ensaios
        if (filtro == "Todos" or e["situacao_cadastro"] == "pendente_revisao")
        and (
            not busca
            or busca in e["codigo_ensaio"].lower()
            or busca in e["descricao"].lower()
            or busca in (e["analito"] or "")
        )
    ]
    tabela = pd.DataFrame(
        {
            "Código": [e["codigo_ensaio"] for e in visiveis],
            "Descrição": [e["descricao"] for e in visiveis],
            "Analito": [e["analito"] or "" for e in visiveis],
            "Categoria": [NOMES_CATEGORIA[e["categoria"]] for e in visiveis],
            "Avalia": ["sim" if e["avalia_conformidade"] else "não" for e in visiveis],
            "Unidade": [sigla_unidade.get(e["id_unidade"], "") for e in visiveis],
            "Situação": ["a revisar" if e["situacao_cadastro"] == "pendente_revisao" else "ativo" for e in visiveis],
            "Pendências": [pendentes.get(e["id_ensaio"], 0) for e in visiveis],
        }
    )
    selecao = st.dataframe(
        tabela,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=chave_lista("cat_tabela", [e["id_ensaio"] for e in visiveis]),
    )
    linha = selecao.selection.rows[0] if selecao.selection.rows else None
    if linha is None or linha >= len(visiveis):
        st.caption("Selecione um ensaio na tabela para revisar.")
    else:
        e = visiveis[linha]
        st.markdown(f"**Ensaio {texto_literal(e['codigo_ensaio'])}**")
        with st.form(f"revisar_{e['id_ensaio']}"):
            descricao = st.text_input("Descrição", e["descricao"], max_chars=200)
            resumida = st.text_input("Descrição resumida", e["descricao_resumida"] or "", max_chars=60)
            analito = st.text_input(
                "Analito",
                e["analito"] or normalizar_analito(e["descricao"]) or "",
                max_chars=120,
                help="Nome normalizado que agrupa códigos do mesmo parâmetro (ex.: pH 793, 794, 1189, 1190).",
            )
            c1, c2, c3 = st.columns(3)
            categoria = c1.selectbox(
                "Categoria", CATEGORIAS, CATEGORIAS.index(e["categoria"]), format_func=NOMES_CATEGORIA.__getitem__
            )
            ids_unidade = [None, *sigla_unidade]
            id_unidade = c2.selectbox(
                "Unidade (do relatório)",
                ids_unidade,
                ids_unidade.index(e["id_unidade"]) if e["id_unidade"] in ids_unidade else 0,
                format_func=lambda i: "—" if i is None else sigla_unidade[i],
            )
            ids_celula = [None, *sigla_celula]
            id_celula = c3.selectbox(
                "Célula",
                ids_celula,
                ids_celula.index(e["id_celula"]) if e["id_celula"] in ids_celula else 0,
                format_func=lambda i: "—" if i is None else sigla_celula[i],
            )
            avalia = st.checkbox("Avaliar conformidade contra legislação", e["avalia_conformidade"])
            concluir = st.checkbox(
                "Revisão concluída (o ensaio fica ativo e as pendências de ensaio desconhecido são fechadas)",
                e["situacao_cadastro"] == "ativo",
            )
            if st.form_submit_button("Salvar", type="primary"):
                revisao = RevisaoEnsaio(
                    descricao, resumida, analito, categoria, avalia, id_unidade, id_celula, concluir
                )
                _executar(
                    lambda: repo.revisar_ensaio(sb, e["id_ensaio"], revisao),
                    f"Ensaio {e['codigo_ensaio']} salvo. Pendências fechadas: {{resultado}}.",
                    "catalogo.revisar",
                    limpar="cat_tabela",
                )

# ---------------- unidades ----------------
with aba_unidades:
    st.caption(
        "A importação reconhece a unidade da planilha pelo apelido (sem diferenciar maiúsculas, espaços nem µ/μ). "
        "Não junte unidades diferentes: µS (condutância) não é µS/cm (condutividade) sem confirmação do IST."
    )
    col_u, col_a = st.columns(2)
    with col_u:
        st.markdown("**Unidades**")
        st.dataframe(
            pd.DataFrame({"Sigla": [u["sigla"] for u in unidades], "Nome": [u["nome"] or "" for u in unidades]}),
            hide_index=True,
            width="stretch",
        )
        with st.form("nova_unidade", clear_on_submit=True):
            sigla = st.text_input("Nova unidade: sigla", max_chars=20)
            nome = st.text_input("Nome", max_chars=80)
            if st.form_submit_button("Cadastrar unidade"):
                _executar(
                    lambda: repo.criar_unidade(sb, sigla, nome), f"Unidade {sigla} cadastrada.", "catalogo.unidade"
                )
    with col_a:
        st.markdown("**Apelidos**")
        st.dataframe(
            pd.DataFrame(
                {
                    "Grafia": [a["alias"] for a in apelidos],
                    "Unidade": [sigla_unidade[a["id_unidade"]] for a in apelidos],
                }
            ),
            hide_index=True,
            width="stretch",
        )
        with st.form("novo_apelido", clear_on_submit=True):
            alias = st.text_input("Novo apelido: grafia como vem do UltraLIMS", max_chars=40)
            alvo = st.selectbox("É a unidade", list(sigla_unidade), format_func=sigla_unidade.__getitem__)
            if alias.strip():
                st.caption(f"Será gravado como '{chave_unidade(alias)}'.")
            if st.form_submit_button("Cadastrar apelido"):
                _executar(
                    lambda: repo.criar_apelido(sb, alias, alvo), "Apelido '{resultado}' cadastrado.", "catalogo.apelido"
                )
        if apelidos:
            with st.form("apagar_apelido"):
                apagar = st.selectbox("Remover apelido", [a["alias"] for a in apelidos])
                if st.form_submit_button("Remover"):
                    _executar(
                        lambda: repo.apagar_apelido(sb, apagar), f"Apelido '{apagar}' removido.", "catalogo.apagar"
                    )

# ---------------- matrizes e origens ----------------
with aba_matrizes:
    nome_matriz = {m["id_matriz"]: m["nome_matriz"] for m in matrizes}
    st.dataframe(
        pd.DataFrame(
            {
                "Matriz": [nome_matriz[o["id_matriz"]] for o in origens],
                "Origem": [o["descricao"] for o in origens],
            }
        ).sort_values(["Matriz", "Origem"]),
        hide_index=True,
        width="stretch",
    )
    col_m, col_o = st.columns(2)
    with col_m, st.form("nova_matriz", clear_on_submit=True):
        nova_matriz = st.text_input("Nova matriz", max_chars=80)
        if st.form_submit_button("Cadastrar matriz"):
            _executar(
                lambda: repo.criar_matriz(sb, nova_matriz), f"Matriz {nova_matriz} cadastrada.", "catalogo.matriz"
            )
    with col_o, st.form("nova_origem", clear_on_submit=True):
        matriz_origem = st.selectbox("Matriz da origem", list(nome_matriz), format_func=nome_matriz.__getitem__)
        nova_origem = st.text_input("Nova origem", max_chars=120)
        if st.form_submit_button("Cadastrar origem"):
            _executar(
                lambda: repo.criar_origem(sb, matriz_origem, nova_origem),
                f"Origem {nova_origem} cadastrada.",
                "catalogo.origem",
            )

# ---------------- células ----------------
with aba_celulas:
    st.dataframe(
        pd.DataFrame({"Sigla": [c["sigla"] for c in celulas], "Descrição": [c["descricao"] or "" for c in celulas]}),
        hide_index=True,
        width="stretch",
    )
    with st.form("nova_celula", clear_on_submit=True):
        sigla_cel = st.text_input("Nova célula: sigla", max_chars=20)
        descricao_cel = st.text_input("Descrição", max_chars=100)
        if st.form_submit_button("Cadastrar célula"):
            _executar(
                lambda: repo.criar_celula(sb, sigla_cel, descricao_cel),
                f"Célula {sigla_cel} cadastrada.",
                "catalogo.celula",
            )
