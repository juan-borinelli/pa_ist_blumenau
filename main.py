"""Entrada do Streamlit: st.navigation montado a partir das permissões do usuário logado.

Rodar: uv run streamlit run main.py
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import streamlit as st


@dataclass(frozen=True)
class Pagina:
    arquivo: str
    titulo: str
    icone: str
    permissao: str
    secao: str


# Uma página por caso de uso; entra aqui quando o arquivo existir.
PAGINAS: list[Pagina] = [
    Pagina("pages/home.py", "Início", ":material/home:", "amostra.ver", "Geral"),
    Pagina("pages/consulta.py", "Consultar amostras", ":material/search:", "amostra.ver", "Geral"),
    Pagina("pages/importar.py", "Importar resultados", ":material/upload:", "lote.importar", "Importação"),
    Pagina("pages/pendencias.py", "Pendências e vínculo", ":material/rule:", "lote.importar", "Importação"),
    Pagina("pages/liberar.py", "Liberar lote", ":material/lock_open:", "lote.liberar", "Conferência"),
    Pagina("pages/conferencia.py", "Conferência", ":material/fact_check:", "relatorio.conferir", "Conferência"),
    Pagina("pages/aprovacao.py", "Aprovação e parecer", ":material/verified:", "relatorio.aprovar", "Conferência"),
    Pagina("pages/exportar.py", "Exportar relatórios", ":material/download:", "relatorio.exportar", "Conferência"),
    Pagina("pages/historico.py", "Histórico e tendência", ":material/monitoring:", "historico.analisar", "Conferência"),
    Pagina("pages/clientes.py", "Clientes e pontos", ":material/location_on:", "cadastro.cliente_ponto", "Cadastros"),
    Pagina("pages/catalogo.py", "Catálogo técnico", ":material/science:", "cadastro.catalogo", "Cadastros"),
    Pagina("pages/regulatorio.py", "Legislações e critérios", ":material/gavel:", "regulatorio.editar", "Cadastros"),
    Pagina("pages/usuarios.py", "Usuários e cargos", ":material/group:", "usuario.gerenciar", "Administração"),
    Pagina("pages/auditoria.py", "Trilha de auditoria", ":material/history:", "auditoria.ver", "Administração"),
    Pagina("pages/senha.py", "Alterar minha senha", ":material/key:", "amostra.ver", "Conta"),
]


def paginas_permitidas(permissoes: frozenset[str], paginas: list[Pagina] = PAGINAS) -> dict[str, list[Pagina]]:
    """Páginas agrupadas por seção, só as que o usuário pode abrir."""
    grupos: dict[str, list[Pagina]] = {}
    for p in paginas:
        if p.permissao in permissoes:
            grupos.setdefault(p.secao, []).append(p)
    return grupos


def _sem_acesso() -> None:
    from login import MSG_SEM_ACESSO

    st.warning(MSG_SEM_ACESSO)


def main() -> None:
    from login import sair, tela_login, usuario_logado, verificar_sessao

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # URLs com filtros podem ter dado pessoal
    st.set_page_config(page_title="Conformidade IST Blumenau", page_icon=":material/science:", layout="wide")

    verificar_sessao()
    auth = usuario_logado()
    if auth is None:
        st.navigation([st.Page(tela_login, title="Entrar", icon=":material/login:")], position="hidden").run()
        return

    grupos = paginas_permitidas(auth["permissoes"])
    navegacao = {
        secao: [st.Page(p.arquivo, title=p.titulo, icon=p.icone, default=p.arquivo == "pages/home.py") for p in ps]
        for secao, ps in grupos.items()
    }
    if not navegacao:  # st.navigation precisa ser chamado sempre; senão o Streamlit lê pages/ sozinho
        navegacao = {"": [st.Page(_sem_acesso, title="Sem acesso", icon=":material/block:")]}
    with st.sidebar:
        st.write(f"**{auth['nome']}**")
        st.caption(auth["cargo"])
        if st.button("Sair", icon=":material/logout:"):
            sair()
    st.navigation(navegacao).run()


if __name__ == "__main__":
    main()
