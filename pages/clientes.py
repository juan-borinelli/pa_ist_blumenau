"""UC09 · Manter clientes e pontos de coleta (legislações padrão e coordenadas) e resolver coordenada divergente."""

from login import cliente as cliente_sb
from login import exigir_permissao

exigir_permissao("cadastro.cliente_ponto")

from decimal import Decimal  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import numero_br, texto_literal  # noqa: E402
from pipeline.cadastros import UFS, Cliente, Ponto  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import clientes as repo  # noqa: E402
from telas import chave_lista  # noqa: E402

sb = cliente_sb()
st.title("Clientes e pontos de coleta")
if aviso := st.session_state.pop("aviso_clientes", None):
    st.success(aviso)


def _executar(acao, mensagem: str, contexto: str) -> None:
    try:
        acao()
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, contexto)
    else:
        st.session_state["aviso_clientes"] = mensagem
        st.rerun()


def _coord(valor: object) -> str:
    return "" if valor is None else numero_br(Decimal(str(valor)))


def _cnpj(c: str | None) -> str:
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if c and len(c) == 14 else (c or "")


try:
    clientes = repo.clientes(sb)
    pontos = repo.pontos(sb)
    legislacoes = repo.legislacoes(sb)
    origens = repo.origens(sb)
    coordenadas = repo.pendencias_de_coordenada(sb)
except Exception as e:
    tratar_erro(e, "clientes.carregar")
    st.stop()

nome_cliente = {c["id_cliente"]: c["nome_reduzido"] or c["razao_social"] for c in clientes}
nome_origem = {o["id_origem"]: f"{(o.get('matriz') or {}).get('nome_matriz', '')} · {o['descricao']}" for o in origens}
nome_legislacao = {lg["id_legislacao"]: lg["nome_legislacao"] for lg in legislacoes if lg["ativo"]}
classes = {
    lg["id_legislacao"]: {c["id_classe"]: c["nome_classe"] for c in lg.get("classe_legislacao") or [] if c["ativo"]}
    for lg in legislacoes
}

aba_clientes, aba_pontos, aba_coord = st.tabs(
    ["Clientes", "Pontos de coleta", f"Coordenadas divergentes ({len(coordenadas)})"]
)

# ---------------- clientes ----------------
with aba_clientes:
    tabela = pd.DataFrame(
        {
            "Razão social": [c["razao_social"] for c in clientes],
            "Nome reduzido": [c["nome_reduzido"] or "" for c in clientes],
            "CNPJ": [_cnpj(c["cnpj"]) for c in clientes],
            "E-mail": [c["email"] or "" for c in clientes],
            "Situação": ["ativo" if c["ativo"] else "inativo" for c in clientes],
        }
    )
    sel = st.dataframe(
        tabela,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=chave_lista("tab_clientes", [c["id_cliente"] for c in clientes]),
    )
    atual = clientes[sel.selection.rows[0]] if sel.selection.rows else None
    st.markdown(f"**{'Editar ' + atual['razao_social'] if atual else 'Novo cliente'}**")
    with st.form(f"form_cliente_{atual['id_cliente'] if atual else 'novo'}", clear_on_submit=atual is None):
        razao = st.text_input("Razão social", (atual or {}).get("razao_social", ""), max_chars=150)
        c1, c2 = st.columns(2)
        reduzido = c1.text_input("Nome reduzido", (atual or {}).get("nome_reduzido") or "", max_chars=60)
        cnpj = c2.text_input("CNPJ", _cnpj((atual or {}).get("cnpj")), max_chars=18)
        c3, c4 = st.columns(2)
        email = c3.text_input("E-mail", (atual or {}).get("email") or "", max_chars=150)
        telefone = c4.text_input("Telefone", (atual or {}).get("telefone") or "", max_chars=20)
        st.caption("Guarde só o contato necessário para o laudo (LGPD).")
        if st.form_submit_button("Salvar cliente", type="primary"):
            dados = Cliente(razao, reduzido, cnpj, email, telefone)
            _executar(
                lambda: repo.salvar_cliente(sb, atual["id_cliente"] if atual else None, dados),
                f"Cliente {razao.strip()} salvo.",
                "clientes.salvar",
            )
    if atual:
        rotulo = "Desativar cliente" if atual["ativo"] else "Reativar cliente"
        if st.button(rotulo, key=f"ativar_cliente_{atual['id_cliente']}"):
            _executar(
                lambda: repo.ativar(sb, "cliente", atual["id_cliente"], not atual["ativo"]),
                f"Cliente {atual['razao_social']} {'desativado' if atual['ativo'] else 'reativado'}.",
                "clientes.ativar",
            )

# ---------------- pontos ----------------
with aba_pontos:
    if not clientes:
        st.info("Cadastre um cliente primeiro.")
    else:
        filtro = st.selectbox(
            "Cliente", [None, *nome_cliente], format_func=lambda i: "Todos" if i is None else nome_cliente[i]
        )
        visiveis = [p for p in pontos if filtro is None or p["id_cliente"] == filtro]
        tabela = pd.DataFrame(
            {
                "Cliente": [nome_cliente.get(p["id_cliente"], "") for p in visiveis],
                "Código": [p["codigo_ponto"] or "" for p in visiveis],
                "Ponto": [p["nome_ponto"] for p in visiveis],
                "Cidade/UF": [f"{p['cidade'] or ''}/{p['uf'] or ''}".strip("/") for p in visiveis],
                "Latitude": [_coord(p["latitude"]) for p in visiveis],
                "Longitude": [_coord(p["longitude"]) for p in visiveis],
                "Legislações": [len(p.get("ponto_legislacao_padrao") or []) for p in visiveis],
                "Situação": ["ativo" if p["ativo"] else "inativo" for p in visiveis],
            }
        )
        sel = st.dataframe(
            tabela,
            hide_index=True,
            width="stretch",
            on_select="rerun",
            selection_mode="single-row",
            key=chave_lista("tab_pontos", [p["id_ponto_coleta"] for p in visiveis]),
        )
        atual = (
            visiveis[sel.selection.rows[0]] if sel.selection.rows and sel.selection.rows[0] < len(visiveis) else None
        )
        st.markdown(f"**{'Editar ' + atual['nome_ponto'] if atual else 'Novo ponto'}**")
        with st.form(f"form_ponto_{atual['id_ponto_coleta'] if atual else 'novo'}", clear_on_submit=atual is None):
            ids_cliente = list(nome_cliente)
            padrao_cliente = (atual or {}).get("id_cliente", filtro)
            id_cliente = st.selectbox(
                "Cliente",
                ids_cliente,
                ids_cliente.index(padrao_cliente) if padrao_cliente in ids_cliente else 0,
                format_func=nome_cliente.__getitem__,
            )
            c1, c2 = st.columns([1, 2])
            codigo = c1.text_input("Código", (atual or {}).get("codigo_ponto") or "", max_chars=30)
            nome = c2.text_input("Nome do ponto", (atual or {}).get("nome_ponto", ""), max_chars=150)
            c3, c4 = st.columns([3, 1])
            cidade = c3.text_input("Cidade", (atual or {}).get("cidade") or "", max_chars=100)
            ufs = ["", *sorted(UFS)]
            uf = c4.selectbox("UF", ufs, ufs.index((atual or {}).get("uf") or ""))
            c5, c6 = st.columns(2)
            lat = c5.text_input("Latitude", _coord((atual or {}).get("latitude")), placeholder="-26,900000")
            lon = c6.text_input("Longitude", _coord((atual or {}).get("longitude")), placeholder="-49,070000")
            ids_origem = [None, *nome_origem]
            origem = st.selectbox(
                "Origem/matriz padrão (preenche a amostra no vínculo)",
                ids_origem,
                ids_origem.index((atual or {}).get("id_origem_padrao")) if atual else 0,
                format_func=lambda i: "—" if i is None else nome_origem[i],
            )
            if st.form_submit_button("Salvar ponto", type="primary"):
                dados = Ponto(id_cliente, nome, codigo, cidade, uf, lat, lon, origem)
                _executar(
                    lambda: repo.salvar_ponto(sb, atual["id_ponto_coleta"] if atual else None, dados),
                    f"Ponto {nome.strip()} salvo.",
                    "clientes.ponto",
                )

        if atual:
            st.markdown("**Legislações padrão** (aplicadas às amostras do ponto na liberação, até 3, nesta ordem)")
            atuais = sorted(atual.get("ponto_legislacao_padrao") or [], key=lambda x: x["ordem"])
            itens = []
            for ordem in range(3):
                antes = atuais[ordem] if ordem < len(atuais) else {}
                c1, c2 = st.columns(2)
                ids_leg = [None, *nome_legislacao]
                id_leg = c1.selectbox(
                    f"Legislação {ordem + 1}",
                    ids_leg,
                    ids_leg.index(antes.get("id_legislacao")) if antes.get("id_legislacao") in ids_leg else 0,
                    format_func=lambda i: "—" if i is None else nome_legislacao[i],
                    key=f"leg_{atual['id_ponto_coleta']}_{ordem}",
                )
                ids_cls = [None, *classes.get(id_leg, {})]
                id_cls = c2.selectbox(
                    "Classe",
                    ids_cls,
                    ids_cls.index(antes.get("id_classe")) if antes.get("id_classe") in ids_cls else 0,
                    format_func=lambda i, lg=id_leg: "Sem classe" if i is None else classes[lg][i],
                    key=f"cls_{atual['id_ponto_coleta']}_{ordem}",
                    disabled=id_leg is None,
                )
                if id_leg is not None:
                    itens.append({"id_legislacao": id_leg, "id_classe": id_cls})
            if st.button("Salvar legislações do ponto", key=f"salvar_leg_{atual['id_ponto_coleta']}"):
                _executar(
                    lambda: repo.definir_legislacoes(sb, atual["id_ponto_coleta"], itens),
                    f"Legislações padrão de {atual['nome_ponto']} salvas.",
                    "clientes.legislacoes",
                )
            rotulo = "Desativar ponto" if atual["ativo"] else "Reativar ponto"
            if st.button(rotulo, key=f"ativar_ponto_{atual['id_ponto_coleta']}"):
                _executar(
                    lambda: repo.ativar(sb, "ponto_coleta", atual["id_ponto_coleta"], not atual["ativo"]),
                    f"Ponto {atual['nome_ponto']} {'desativado' if atual['ativo'] else 'reativado'}.",
                    "clientes.ativar_ponto",
                )

# ---------------- coordenadas divergentes ----------------
with aba_coord:
    st.caption(
        "Geradas no vínculo quando a coordenada lançada na coleta (ensaio 8438) fica longe do ponto cadastrado. "
        "Pode ser coleta no ponto errado ou cadastro errado. Não bloqueiam a liberação."
    )
    if not coordenadas:
        st.write("Nenhuma em aberto.")
    for p in coordenadas:
        amostra = p.get("amostra") or {}
        ponto = amostra.get("ponto_coleta") or {}
        with st.container(border=True):
            st.write(texto_literal(p["mensagem"]))
            st.caption(
                f"Coleta: {p['valor_original'] or '—'} · Ponto: {_coord(ponto.get('latitude')) or '—'}, "
                f"{_coord(ponto.get('longitude')) or '—'} · Lote {p['id_lote']}"
            )
            c1, c2 = st.columns([1, 2])
            if c1.button("Usar a coordenada da coleta no ponto", key=f"aceitar_{p['id_pendencia']}"):
                _executar(
                    lambda p=p: repo.aceitar_coordenada(sb, p),
                    f"Coordenada do ponto {ponto.get('nome_ponto', '')} atualizada.",
                    "clientes.aceitar_coord",
                )
            justificativa = c2.text_input(
                "Ou mantenha o cadastro, explicando", key=f"just_{p['id_pendencia']}", max_chars=300
            )
            if c2.button("Manter cadastro do ponto", key=f"manter_{p['id_pendencia']}"):
                _executar(
                    lambda p=p, j=justificativa: repo.manter_cadastro(sb, p["id_pendencia"], j),
                    "Pendência resolvida mantendo o cadastro.",
                    "clientes.manter_coord",
                )
