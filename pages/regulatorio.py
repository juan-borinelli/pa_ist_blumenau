"""UC12 · Manter legislações, classes e critérios (VMP digitado e interpretado) e conversões de unidade."""

from login import cliente, exigir_permissao

exigir_permissao("regulatorio.editar")

from datetime import date  # noqa: E402
from decimal import Decimal  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br, numero_br, texto_literal  # noqa: E402
from pipeline.arquivo import ArquivoInvalido, hash_sha256  # noqa: E402
from pipeline.legislacao_pdf import (  # noqa: E402
    IMPORTAVEIS,
    STATUS,
    ContextoImportacao,
    ler_relatorio_legislacao,
    normalizar,
    payload_importacao,
    planejar_importacao,
    sugerir,
)
from pipeline.regulatorio import (  # noqa: E402
    NovoCriterio,
    descricao_limite_banco,
    fim_da_versao_anterior,
    limites_conflitantes,
)
from repositorio import ErroNegocio  # noqa: E402
from repositorio import regulatorio as repo  # noqa: E402

sb = cliente()
st.title("Legislações e critérios")
if aviso := st.session_state.pop("aviso_regulatorio", None):
    st.success(aviso)


def _executar(acao, mensagem, contexto: str) -> None:
    """mensagem: texto ou função (para mensagens que dependem do resultado da ação)."""
    try:
        acao()
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, contexto)
    else:
        st.session_state["aviso_regulatorio"] = mensagem() if callable(mensagem) else mensagem
        st.rerun()


try:
    orgaos = repo.orgaos(sb)
    legislacoes = repo.legislacoes(sb)
    criterios = repo.criterios(sb)
    ensaios = repo.ensaios(sb)
    unidades, catalogo_unidades = repo.unidades(sb)
    matrizes, origens = repo.matrizes_e_origens(sb)
    conversoes = repo.conversoes(sb)
except Exception as e:
    tratar_erro(e, "regulatorio.carregar")
    st.stop()

sigla_orgao = {o["id_orgao"]: o["sigla"] for o in orgaos}
nome_leg = {lg["id_legislacao"]: lg["nome_legislacao"] for lg in legislacoes}
classes_de = {lg["id_legislacao"]: lg.get("classe_legislacao") or [] for lg in legislacoes}
nome_classe = {c["id_classe"]: c["nome_classe"] for cs in classes_de.values() for c in cs}
ensaio_por_id = {e["id_ensaio"]: e for e in ensaios}
sigla_unidade = {u["id_unidade"]: u["sigla"] for u in unidades}
nome_matriz = {m["id_matriz"]: m["nome_matriz"] for m in matrizes}
nome_origem = {o["id_origem"]: o["descricao"] for o in origens}
analito_por_ensaio = {e["id_ensaio"]: e["analito"] for e in ensaios}
hoje = date.today()


def _rotulo_ensaio(i: int) -> str:
    e = ensaio_por_id[i]
    return f"{e['codigo_ensaio']} · {e['descricao']}"


def _vigente(c: dict) -> bool:
    fim = c["vigencia_fim"]
    return (
        c["ativo"]
        and date.fromisoformat(c["vigencia_inicio"]) <= hoje
        and (fim is None or date.fromisoformat(fim) >= hoje)
    )


aba_leg, aba_crit, aba_pdf, aba_conv = st.tabs(
    ["Legislações e classes", "Critérios", "Importar do PDF", "Conversões de unidade"]
)

# ---------------- legislações ----------------
with aba_leg:
    tabela = pd.DataFrame(
        {
            "Legislação": [lg["nome_legislacao"] for lg in legislacoes],
            "Órgão": [sigla_orgao.get(lg["id_orgao"], "") for lg in legislacoes],
            "Vigência": [
                f"{data_br(lg['data_inicio_vigencia'])} a {data_br(lg['data_fim_vigencia']) or 'atual'}"
                if lg["data_inicio_vigencia"]
                else ""
                for lg in legislacoes
            ],
            "Classes": [
                ", ".join(c["nome_classe"] for c in classes_de[lg["id_legislacao"]] if c["ativo"]) or "Sem classe"
                for lg in legislacoes
            ],
            "Critérios": [sum(c["id_legislacao"] == lg["id_legislacao"] for c in criterios) for lg in legislacoes],
            "Situação": ["ativa" if lg["ativo"] else "inativa" for lg in legislacoes],
        }
    )
    sel = st.dataframe(
        tabela, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="tab_leg"
    )
    atual = legislacoes[sel.selection.rows[0]] if sel.selection.rows else None
    st.markdown(f"**{'Editar ' + atual['nome_legislacao'] if atual else 'Nova legislação'}**")
    with st.form(f"form_leg_{atual['id_legislacao'] if atual else 'nova'}", clear_on_submit=atual is None):
        c1, c2, c3 = st.columns([3, 1, 1])
        nome = c1.text_input(
            "Nome", (atual or {}).get("nome_legislacao", ""), max_chars=120, placeholder="CONAMA 430/2011"
        )
        numero = c2.text_input("Número", (atual or {}).get("numero_legislacao") or "", max_chars=40)
        ids_org = [None, *sigla_orgao]
        orgao = c3.selectbox(
            "Órgão",
            ids_org,
            ids_org.index((atual or {}).get("id_orgao")) if (atual or {}).get("id_orgao") in ids_org else 0,
            format_func=lambda i: "—" if i is None else sigla_orgao[i],
        )
        c4, c5 = st.columns(2)
        ini = (atual or {}).get("data_inicio_vigencia")
        fim = (atual or {}).get("data_fim_vigencia")
        inicio = c4.date_input("Início da vigência", date.fromisoformat(ini) if ini else None, format="DD/MM/YYYY")
        termino = c5.date_input(
            "Fim da vigência (vazio = em vigor)", date.fromisoformat(fim) if fim else None, format="DD/MM/YYYY"
        )
        descricao = st.text_area("Descrição", (atual or {}).get("descricao") or "")
        if st.form_submit_button("Salvar legislação", type="primary"):
            dados = dict(
                nome_legislacao=nome, numero_legislacao=numero, descricao=descricao, id_orgao=orgao,
                data_inicio_vigencia=inicio, data_fim_vigencia=termino,
            )  # fmt: skip
            _executar(
                lambda: repo.salvar_legislacao(sb, atual["id_legislacao"] if atual else None, dados),
                f"Legislação {nome.strip()} salva.",
                "regulatorio.legislacao",
            )
    if atual:
        st.markdown("**Classes**")
        for c in classes_de[atual["id_legislacao"]]:
            col_n, col_b = st.columns([4, 1])
            col_n.write(f"{c['nome_classe']}{'' if c['ativo'] else ' (inativa)'}")
            if col_b.button("Desativar" if c["ativo"] else "Reativar", key=f"cls_{c['id_classe']}"):
                _executar(
                    lambda c=c: repo.ativar_classe(sb, c["id_classe"], not c["ativo"]),
                    f"Classe {c['nome_classe']} atualizada.",
                    "regulatorio.ativar_classe",
                )
        with st.form("nova_classe", clear_on_submit=True):
            c1, c2 = st.columns([1, 2])
            nova = c1.text_input("Nova classe", max_chars=80, placeholder="Classe 2")
            desc_cls = c2.text_input("Descrição da classe")
            if st.form_submit_button("Cadastrar classe"):
                _executar(
                    lambda: repo.criar_classe(sb, atual["id_legislacao"], nova, desc_cls),
                    f"Classe {nova.strip()} cadastrada.",
                    "regulatorio.classe",
                )
        if st.button("Desativar legislação" if atual["ativo"] else "Reativar legislação", key="ativar_leg"):
            _executar(
                lambda: repo.ativar_legislacao(sb, atual["id_legislacao"], not atual["ativo"]),
                f"Legislação {atual['nome_legislacao']} atualizada.",
                "regulatorio.ativar_leg",
            )
    with st.expander("Órgãos emissores"):
        st.write(", ".join(f"{o['sigla']} ({o['nome']})" if o["nome"] else o["sigla"] for o in orgaos) or "Nenhum.")
        with st.form("novo_orgao", clear_on_submit=True):
            c1, c2 = st.columns([1, 3])
            sigla = c1.text_input("Sigla", max_chars=20)
            nome_org = c2.text_input("Nome", max_chars=150)
            if st.form_submit_button("Cadastrar órgão"):
                _executar(
                    lambda: repo.salvar_orgao(sb, sigla, nome_org),
                    f"Órgão {sigla.strip()} cadastrado.",
                    "regulatorio.orgao",
                )

# ---------------- critérios ----------------
with aba_crit:
    if not legislacoes:
        st.info("Cadastre uma legislação primeiro.")
    else:
        id_leg = st.selectbox("Legislação", list(nome_leg), format_func=nome_leg.__getitem__, key="crit_leg")
        da_leg = [c for c in criterios if c["id_legislacao"] == id_leg]
        so_vigentes = st.toggle("Só os vigentes hoje", value=True, key="crit_vigentes")
        visiveis = [c for c in da_leg if not so_vigentes or _vigente(c)]
        tabela = pd.DataFrame(
            {
                "Ensaio": [_rotulo_ensaio(c["id_ensaio"]) for c in visiveis],
                "Classe": [nome_classe.get(c["id_classe"], "Sem classe") for c in visiveis],
                "Matriz/origem": [
                    " · ".join(filter(None, [nome_matriz.get(c["id_matriz"]), nome_origem.get(c["id_origem"])]))
                    or "qualquer"
                    for c in visiveis
                ],
                "VMP": [c["texto_vmp"] for c in visiveis],
                "Interpretação": [descricao_limite_banco(c) for c in visiveis],
                "Unidade": [sigla_unidade.get(c["id_unidade"], "") for c in visiveis],
                "Vigência": [
                    f"{data_br(c['vigencia_inicio'])} a {data_br(c['vigencia_fim']) or 'atual'}" for c in visiveis
                ],
            }
        )
        sel = st.dataframe(
            tabela, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="tab_crit"
        )
        escolhido = (
            visiveis[sel.selection.rows[0]] if sel.selection.rows and sel.selection.rows[0] < len(visiveis) else None
        )

        def _formulario_vmp(prefixo: str, unidade_padrao: int | None) -> tuple[str, int | None]:
            """VMP + unidade fora de form, para a interpretação aparecer enquanto se digita."""
            c1, c2 = st.columns([3, 1])
            texto = c1.text_input(
                "VMP como na legislação", key=f"{prefixo}_vmp", placeholder="até 15,00 · de 6,00 a 9,00 · Ausente"
            )
            ids_uni = list(sigla_unidade)
            unidade = c2.selectbox(
                "Unidade da legislação",
                ids_uni,
                ids_uni.index(unidade_padrao) if unidade_padrao in ids_uni else 0,
                format_func=sigla_unidade.__getitem__,
                key=f"{prefixo}_uni",
            )
            return texto, unidade

        def _previa(novo: NovoCriterio) -> list[str]:
            erros = novo.erros(catalogo_unidades) if novo.texto_vmp.strip() else ["Digite o VMP."]
            if novo.texto_vmp.strip():
                if erros:
                    st.error(" ".join(erros))
                else:
                    st.info(f"Interpretação: **{novo.descricao()}** {sigla_unidade[novo.id_unidade]}")
            return erros

        if escolhido:
            e = ensaio_por_id[escolhido["id_ensaio"]]
            st.markdown(
                f"**{texto_literal(_rotulo_ensaio(escolhido['id_ensaio']))}** · {texto_literal(escolhido['texto_vmp'])}"
            )
            acao = st.radio(
                "Ação", ["Nova versão (mudança de limite)", "Encerrar vigência"], horizontal=True, key="crit_acao"
            )
            if acao.startswith("Nova"):
                st.caption(
                    "O critério atual termina na véspera do início da nova versão. Critério já usado nunca é editado."
                )
                texto, unidade = _formulario_vmp(f"versao_{escolhido['id_criterio']}", escolhido["id_unidade"])
                inicio = st.date_input("Início da nova versão", hoje, format="DD/MM/YYYY", key="versao_inicio")
                novo = NovoCriterio(
                    escolhido["id_legislacao"], escolhido["id_classe"], escolhido["id_ensaio"], escolhido["id_matriz"],
                    escolhido["id_origem"], unidade, texto, inicio,
                )  # fmt: skip
                erros = _previa(novo)
                if not erros:
                    st.caption(
                        f"A versão atual passa a terminar em {data_br(fim_da_versao_anterior(inicio).isoformat())}."
                    )
                if st.button("Criar nova versão", type="primary", disabled=bool(erros)):
                    _executar(
                        lambda: repo.nova_versao(sb, escolhido["id_criterio"], novo, catalogo_unidades),
                        f"Nova versão do critério de {e['codigo_ensaio']} criada.",
                        "regulatorio.versao",
                    )
            else:
                fim = st.date_input("Último dia de vigência", hoje, format="DD/MM/YYYY", key="crit_fim")
                if st.button("Encerrar vigência", type="primary"):
                    _executar(
                        lambda: repo.encerrar_criterio(sb, escolhido["id_criterio"], fim),
                        f"Vigência do critério de {e['codigo_ensaio']} encerrada em {data_br(fim.isoformat())}.",
                        "regulatorio.encerrar",
                    )

        st.divider()
        st.markdown("**Novo critério**")
        avaliados = [e["id_ensaio"] for e in ensaios]
        id_ensaio = st.selectbox(
            "Ensaio",
            avaliados,
            format_func=_rotulo_ensaio,
            key="novo_ensaio",
            index=None,
            placeholder="Digite o código ou o nome",
        )
        if id_ensaio is not None:
            ens = ensaio_por_id[id_ensaio]
            if not ens["avalia_conformidade"]:
                st.warning(
                    "Este ensaio não está marcado para avaliar conformidade no catálogo (UC10): "
                    "o critério não será usado."
                )
            c1, c2, c3 = st.columns(3)
            cls_ids = [None, *(c["id_classe"] for c in classes_de[id_leg] if c["ativo"])]
            id_classe = c1.selectbox(
                "Classe", cls_ids, format_func=lambda i: "Sem classe" if i is None else nome_classe[i], key="novo_cls"
            )
            mat_ids = [None, *nome_matriz]
            id_matriz = c2.selectbox(
                "Matriz", mat_ids, format_func=lambda i: "qualquer" if i is None else nome_matriz[i], key="novo_mat"
            )
            ori_ids = [
                None,
                *(o["id_origem"] for o in origens if id_matriz is not None and o["id_matriz"] == id_matriz),
            ]
            id_origem = c3.selectbox(
                "Origem", ori_ids, format_func=lambda i: "qualquer" if i is None else nome_origem[i], key="novo_ori"
            )
            texto, unidade = _formulario_vmp("novo", ens["id_unidade"])
            c4, c5 = st.columns(2)
            inicio = c4.date_input("Início da vigência", date(2000, 1, 1), format="DD/MM/YYYY", key="novo_ini")
            fim = c5.date_input("Fim da vigência (vazio = em vigor)", None, format="DD/MM/YYYY", key="novo_fim")
            with st.expander("Alarme e textos de parecer (opcional)"):
                a1, a2 = st.columns(2)
                alarme_min = a1.text_input("Alarme mínimo", key="novo_amin")
                alarme_max = a2.text_input("Alarme máximo", key="novo_amax")
                fav = st.text_area("Texto de parecer favorável", key="novo_fav")
                desf = st.text_area("Texto de parecer desfavorável", key="novo_desf")
            novo = NovoCriterio(
                id_leg,
                id_classe,
                id_ensaio,
                id_matriz,
                id_origem,
                unidade,
                texto,
                inicio,
                fim,
                fav,
                desf,
                alarme_min,
                alarme_max,
            )
            erros = _previa(novo)
            conflitos = [] if erros else limites_conflitantes(novo, criterios, analito_por_ensaio)
            confirmado = True
            if conflitos:
                st.warning(
                    f"Limite conflitante: o analito '{ens['analito']}' já tem outro limite nesta legislação, "
                    "classe, matriz e origem: "
                    + "; ".join(f"{_rotulo_ensaio(c['id_ensaio'])}: {descricao_limite_banco(c)}" for c in conflitos)
                )
                confirmado = st.checkbox("Confirmo que os limites são diferentes de propósito", key="novo_conflito")
            if st.button("Cadastrar critério", type="primary", disabled=bool(erros) or not confirmado):
                _executar(
                    lambda: repo.criar_criterio(sb, novo, catalogo_unidades),
                    f"Critério de {ens['codigo_ensaio']} cadastrado.",
                    "regulatorio.criterio",
                )

# ---------------- importar do PDF do UltraLIMS ----------------
NAO_IMPORTAR = -1


def _ler_pdf(arquivo) -> object | None:
    """Lê uma vez por arquivo (guardado na sessão deste usuário pelo hash; o arquivo em si não é guardado)."""
    conteudo = arquivo.getvalue()
    chave = hash_sha256(conteudo)
    lido = st.session_state.get("pdf_leg_lido")
    if lido and lido[0] == chave:
        return lido[1]
    try:
        rel = ler_relatorio_legislacao(conteudo, arquivo.name)
    except ArquivoInvalido as e:
        st.error(str(e))
        return None
    except Exception as e:
        tratar_erro(e, "regulatorio.pdf_ler")
        return None
    st.session_state["pdf_leg_lido"] = (chave, rel)
    return rel


def _limpar_importacao_pdf() -> None:
    """Depois de importar, a tela volta ao início: a prévia antiga não vale mais (o cadastro mudou)."""
    st.session_state["pdf_leg_rodada"] = st.session_state.get("pdf_leg_rodada", 0) + 1
    for chave in [k for k in st.session_state if k.startswith(("pdf_leg_", "pdf_conf_")) and k != "pdf_leg_rodada"]:
        del st.session_state[chave]


def _importacao_pdf(rel) -> None:
    st.markdown(
        f"**No PDF:** {texto_literal(rel.legislacao)} · matriz {texto_literal(rel.matriz)} · "
        f"origem {texto_literal(rel.origem)}"
    )
    for aviso in rel.nao_lidas:
        st.warning(f"Linha não lida ({texto_literal(aviso)}): confira no UltraLIMS e cadastre à mão na aba Critérios.")

    c1, c2, c3 = st.columns(3)
    ids_leg = [None, *nome_leg]
    sugerida = sugerir(rel.legislacao, nome_leg)
    id_leg = c1.selectbox(
        "Legislação no sistema", ids_leg, ids_leg.index(sugerida),
        format_func=lambda i: "Nova legislação" if i is None else nome_leg[i], key="pdf_leg_id",
    )  # fmt: skip
    ids_mat = [None, *nome_matriz]
    id_matriz = c2.selectbox(
        "Matriz", ids_mat, ids_mat.index(sugerir(rel.matriz, nome_matriz)),
        format_func=lambda i: "qualquer" if i is None else nome_matriz[i], key="pdf_leg_mat",
    )  # fmt: skip
    da_matriz = {o["id_origem"]: o["descricao"] for o in origens if o["id_matriz"] == id_matriz}
    ids_ori = [None, *da_matriz]
    id_origem = c3.selectbox(
        "Origem", ids_ori, ids_ori.index(sugerir(rel.origem, da_matriz)),
        format_func=lambda i: "qualquer" if i is None else da_matriz[i], key=f"pdf_leg_ori_{id_matriz}",
    )  # fmt: skip
    if id_matriz is None or id_origem is None:
        st.warning(
            "Sem matriz ou origem, o critério vale para qualquer uma. Se a do PDF não está na lista, cadastre-a no "
            "Catálogo (UC10) antes de importar."
        )

    legislacao: dict = {"id_legislacao": id_leg}
    inicio_padrao = hoje
    if id_leg is None:
        n1, n2, n3 = st.columns([3, 1, 1])
        nome_novo = n1.text_input("Nome da nova legislação", rel.legislacao, max_chars=120, key="pdf_leg_nome")
        ids_org = [None, *sigla_orgao]
        orgao = n2.selectbox(
            "Órgão", ids_org, format_func=lambda i: "—" if i is None else sigla_orgao[i], key="pdf_leg_org"
        )
        ini_leg = n3.date_input("Início da vigência da lei", None, format="DD/MM/YYYY", key="pdf_leg_ini")
        legislacao = {
            "id_legislacao": None, "nome_legislacao": nome_novo.strip(), "id_orgao": orgao,
            "data_inicio_vigencia": ini_leg.isoformat() if ini_leg else None,
        }  # fmt: skip
        inicio_padrao = ini_leg or hoje
    else:
        ini_leg = next(lg["data_inicio_vigencia"] for lg in legislacoes if lg["id_legislacao"] == id_leg)
        inicio_padrao = date.fromisoformat(ini_leg) if ini_leg else hoje
    v1, v2 = st.columns(2)
    inicio = v1.date_input(
        "Início da vigência dos critérios", inicio_padrao, format="DD/MM/YYYY", key=f"pdf_leg_vig_{id_leg}"
    )
    ausente = v2.checkbox(
        "Ler máximo 0,000001 em Aus/Pres como 'Ausente'",
        key="pdf_leg_ausente",
        help="É como o UltraLIMS parece gravar 'Ausente' (pergunta 16 ao IST). Sem marcar, essas linhas não entram.",
    )

    ctx = ContextoImportacao(
        id_legislacao=id_leg, id_matriz=id_matriz, id_origem=id_origem, vigencia_inicio=inicio,
        unidades=catalogo_unidades, ensaio_por_codigo={e["codigo_ensaio"]: e for e in ensaios},
        classe_por_nome={normalizar(c["nome_classe"]): c["id_classe"] for c in classes_de.get(id_leg, [])},
        criterios=[c for c in criterios if c["id_legislacao"] == id_leg], ausente_confirmado=ausente,
    )  # fmt: skip
    conflitos = [i for i in planejar_importacao(rel, ctx) if i.status == "conflito"]
    escolhas: dict[str, int | None] = {}
    if conflitos:
        st.markdown("**Conflitos: o mesmo ensaio aparece com limites diferentes. Escolha a linha válida.**")
        for item in conflitos:
            escolha = st.radio(
                f"{item.codigo} · {item.descricao} ({item.classe or 'Sem classe'})",
                [*range(len(item.variantes)), NAO_IMPORTAR], index=None,
                format_func=lambda k, item=item: "Não importar" if k == NAO_IMPORTAR else item.variantes[k].rotulo(),
                key=f"pdf_conf_{item.chave}",
            )  # fmt: skip
            if escolha is not None:  # None = ainda não escolheu
                escolhas[item.chave] = None if escolha == NAO_IMPORTAR else escolha
    itens = planejar_importacao(rel, ContextoImportacao(**{**ctx.__dict__, "escolhas": escolhas}))
    sem_escolha = [i for i in itens if i.status == "conflito"]

    contagem = {s: sum(i.status == s for i in itens) for s in STATUS}
    ensaios_novos = len({i.codigo for i in itens if i.status in IMPORTAVEIS and i.ensaio_novo})
    m = st.columns(4)
    m[0].metric("Novos critérios", contagem["novo"])
    m[1].metric("Novas versões", contagem["nova_versao"])
    m[2].metric("Iguais ao cadastro", contagem["igual"])
    m[3].metric("Não entram", len(itens) - contagem["novo"] - contagem["nova_versao"] - contagem["igual"])
    if ensaios_novos:
        st.info(
            f"{ensaios_novos} ensaio(s) do PDF não estão no catálogo: entram como pendentes de revisão, com o nome e "
            "a unidade do PDF. O critério só é usado depois que o ensaio for revisado no Catálogo (UC10)."
        )

    def _obs(i) -> str:
        partes = [i.motivo] if i.motivo else []
        if i.ensaio_novo:
            partes.append("ensaio novo no catálogo")
        if i.repeticoes > 1:
            partes.append(f"{i.repeticoes} linhas iguais no PDF")
        return "; ".join(partes)

    filtro = st.multiselect(
        "Mostrar", list(STATUS), default=[s for s in STATUS if contagem[s]], format_func=STATUS.__getitem__,
        key="pdf_leg_filtro",
    )  # fmt: skip
    visiveis = [i for i in itens if i.status in filtro]
    st.dataframe(
        pd.DataFrame(
            {
                "Ensaio": [i.codigo for i in visiveis],
                "Descrição": [i.descricao for i in visiveis],
                "Classe": [i.classe or "Sem classe" for i in visiveis],
                "VMP": [i.texto_vmp or "" for i in visiveis],
                "Unidade": [i.unidade for i in visiveis],
                "Situação": [STATUS[i.status] for i in visiveis],
                "Observação": [_obs(i) for i in visiveis],
            }
        ),
        hide_index=True,
        width="stretch",
    )

    a_importar = contagem["novo"] + contagem["nova_versao"]
    if sem_escolha:
        st.caption(f"Resolva os {len(sem_escolha)} conflito(s) acima para liberar a importação.")
    nome_ok = id_leg is not None or bool(legislacao.get("nome_legislacao"))
    if st.button(
        f"Importar {a_importar} critério(s)",
        type="primary",
        disabled=not a_importar or bool(sem_escolha) or not nome_ok,
    ):
        payload = payload_importacao(itens, ctx, legislacao)

        resultado: dict = {}
        _executar(
            lambda: (resultado.update(repo.importar_legislacao_pdf(sb, payload)), _limpar_importacao_pdf()),
            lambda: (
                f"Importados {resultado['criterios']} critério(s) ({resultado['versoes']} nova(s) versão(ões)), "
                f"{resultado['ensaios_criados']} ensaio(s) e {resultado['classes_criadas']} classe(s) novos. "
                "Para conferir, envie o PDF de novo e escolha a legislação na lista."
            ),
            "regulatorio.pdf_importar",
        )


with aba_pdf:
    st.caption(
        "Envie o relatório 'Ensaios da Legislação' exportado do UltraLIMS (uma legislação, matriz e origem por "
        "arquivo). Confira a prévia antes de importar. O arquivo não é guardado."
    )
    arquivo_pdf = st.file_uploader(
        "PDF do UltraLIMS", type=["pdf"], key=f"pdf_arquivo_{st.session_state.get('pdf_leg_rodada', 0)}"
    )
    if arquivo_pdf is not None and (relatorio := _ler_pdf(arquivo_pdf)) is not None:
        _importacao_pdf(relatorio)

# ---------------- conversões ----------------
with aba_conv:
    st.caption(
        "Usadas só para COMPARAR (o relatório mostra a unidade do ensaio). "
        "Valor na unidade de destino = valor × fator. Pendente de aprovação do IST (docs/06-decisoes.md, pergunta 5)."
    )
    st.dataframe(
        pd.DataFrame(
            {
                "De": [sigla_unidade.get(c["id_unidade_origem"], "") for c in conversoes],
                "Para": [sigla_unidade.get(c["id_unidade_destino"], "") for c in conversoes],
                "Fator": [numero_br(Decimal(str(c["fator"]))) for c in conversoes],
                "Aprovada por": [(c.get("usuario") or {}).get("nome", "") for c in conversoes],
                "Em": [data_br(c["aprovado_em"]) for c in conversoes],
            }
        ),
        hide_index=True,
        width="stretch",
    )
    with st.form("nova_conversao", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        ids_uni = list(sigla_unidade)
        de = c1.selectbox("De", ids_uni, format_func=sigla_unidade.__getitem__)
        para = c2.selectbox("Para", ids_uni, format_func=sigla_unidade.__getitem__)
        fator = c3.text_input("Fator", placeholder="0,001")
        if st.form_submit_button("Aprovar conversão"):
            _executar(
                lambda: repo.criar_conversao(sb, de, para, fator),
                f"Conversão {sigla_unidade[de]} → {sigla_unidade[para]} aprovada.",
                "regulatorio.conversao",
            )
    if conversoes:
        with st.form("apagar_conversao"):
            opcoes = [(c["id_unidade_origem"], c["id_unidade_destino"]) for c in conversoes]
            par = st.selectbox(
                "Remover conversão",
                opcoes,
                format_func=lambda p: f"{sigla_unidade.get(p[0], '')} → {sigla_unidade.get(p[1], '')}",
            )
            if st.form_submit_button("Remover"):
                _executar(
                    lambda: repo.apagar_conversao(sb, *par), "Conversão removida.", "regulatorio.apagar_conversao"
                )
