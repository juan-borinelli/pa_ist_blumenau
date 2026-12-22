"""UC13 · Administrar usuários e cargos (convite e MFA pelo painel do Supabase, opção a)."""

from login import cliente, exigir_permissao, usuario_logado

exigir_permissao("usuario.gerenciar")

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from erros import tratar_erro  # noqa: E402
from formatos import data_br  # noqa: E402
from pipeline.cadastros import Usuario  # noqa: E402
from repositorio import ErroNegocio  # noqa: E402
from repositorio import usuarios as repo  # noqa: E402
from telas import chave_lista  # noqa: E402

auth = usuario_logado()
assert auth is not None
sb = cliente()

st.title("Usuários e cargos")
if aviso := st.session_state.pop("aviso_usuarios", None):
    st.success(aviso)


def _executar(acao, mensagem: str, contexto: str) -> None:
    try:
        acao()
    except ErroNegocio as e:
        st.error(str(e))
    except Exception as e:
        tratar_erro(e, contexto)
    else:
        st.session_state["aviso_usuarios"] = mensagem
        st.rerun()


try:
    usuarios = repo.usuarios(sb)
    cargos = repo.cargos(sb)
    contas = repo.contas_sem_cadastro(sb)
except Exception as e:
    tratar_erro(e, "usuarios.carregar")
    st.stop()

nome_cargo = {c["id_cargo"]: f"{c['nome']} (nível {c['nivel']})" for c in cargos}
ids_cargo = list(nome_cargo)

with st.expander("Como dar acesso a alguém", expanded=not usuarios or bool(contas)):
    st.markdown(
        "1. No painel do Supabase, **Authentication → Users → Add user → Create new user**: e-mail, uma senha "
        "provisória e **Auto Confirm User** marcado.\n"
        "2. Volte aqui: a conta aparece em **Contas aguardando cadastro**. Dê nome e cargo.\n"
        "3. Passe a senha provisória à pessoa por um canal seguro. No primeiro acesso ela troca em "
        "**Conta → Alterar minha senha**.\n\n"
        "O convite por e-mail (Invite user) ainda não funciona com o app: o link do Supabase não chega ao Streamlit. "
        "Ele fica para depois do deploy (docs/06-decisoes.md). Redefinir MFA também é pelo painel."
    )

# ---------------- contas aguardando ----------------
st.subheader(f"Contas aguardando cadastro ({len(contas)})")
if not contas:
    st.caption("Nenhuma. Toda conta do Supabase Auth já tem nome e cargo.")
for conta in contas:
    with st.form(f"cadastrar_{conta['id']}", border=True):
        st.markdown(
            f"**{conta['email']}** · convidada em {data_br(conta['criado_em'])}"
            + ("" if conta["confirmado"] else " · ainda não aceitou o convite")
        )
        c1, c2 = st.columns([2, 1])
        nome = c1.text_input("Nome", max_chars=150, key=f"nome_{conta['id']}")
        cargo = c2.selectbox("Cargo", ids_cargo, format_func=nome_cargo.__getitem__, key=f"cargo_{conta['id']}")
        c3, c4, c5 = st.columns(3)
        matricula = c3.text_input("Matrícula", max_chars=30, key=f"mat_{conta['id']}")
        registro = c4.text_input("Registro profissional", max_chars=30, key=f"reg_{conta['id']}")
        funcao = c5.text_input("Função", max_chars=80, key=f"fun_{conta['id']}")
        if st.form_submit_button("Dar acesso", type="primary"):
            novo = Usuario(nome, cargo, matricula, registro, funcao)
            _executar(
                lambda c=conta, n=novo: repo.cadastrar(sb, c["id"], n),
                f"{nome.strip()} cadastrado(a) como {nome_cargo[cargo]}.",
                "usuarios.cadastrar",
            )

# ---------------- usuários ----------------
st.subheader("Usuários")
tabela = pd.DataFrame(
    {
        "Nome": [u["nome"] for u in usuarios],
        "E-mail": [u["email"] or "" for u in usuarios],
        "Cargo": [nome_cargo.get(u["id_cargo"], "") for u in usuarios],
        "Função": [u["funcao"] or "" for u in usuarios],
        "Último acesso": [data_br(u["ultimo_login"], com_hora=True) for u in usuarios],
        "Situação": ["ativo" if u["ativo"] else "inativo" for u in usuarios],
    }
)
sel = st.dataframe(
    tabela,
    hide_index=True,
    width="stretch",
    on_select="rerun",
    selection_mode="single-row",
    key=chave_lista("tab_usuarios", [u["id_usuario"] for u in usuarios]),
)
if not sel.selection.rows:
    st.caption("Selecione um usuário para editar. Desativar mantém o histórico (a pessoa perde o acesso na hora).")
else:
    u = usuarios[sel.selection.rows[0]]
    proprio = u["id_usuario"] == auth["id"]
    with st.form(f"editar_{u['id_usuario']}"):
        st.markdown(f"**{u['nome']}** · {u['email'] or ''}")
        c1, c2 = st.columns([2, 1])
        nome = c1.text_input("Nome", u["nome"], max_chars=150)
        cargo = c2.selectbox(
            "Cargo",
            ids_cargo,
            ids_cargo.index(u["id_cargo"]),
            format_func=nome_cargo.__getitem__,
            disabled=proprio,
            help="Você não pode mudar o próprio cargo." if proprio else None,
        )
        c3, c4, c5 = st.columns(3)
        matricula = c3.text_input("Matrícula", u["matricula"] or "", max_chars=30)
        registro = c4.text_input("Registro profissional", u["registro_profissional"] or "", max_chars=30)
        funcao = c5.text_input("Função", u["funcao"] or "", max_chars=80)
        ativo = st.checkbox("Ativo", u["ativo"], disabled=proprio)
        if st.form_submit_button("Salvar", type="primary"):
            dados = Usuario(nome, u["id_cargo"] if proprio else cargo, matricula, registro, funcao)
            _executar(
                lambda: repo.atualizar(sb, u["id_usuario"], dados, u["ativo"] if proprio else ativo),
                f"{nome.strip()} atualizado(a).",
                "usuarios.atualizar",
            )
