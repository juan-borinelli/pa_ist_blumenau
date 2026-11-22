"""UC11 · o que aprovar() e devolver() mandam ao banco (cliente Supabase falso, sem rede)."""

import pytest

import login
from repositorio import ErroNegocio
from repositorio import aprovacao as repo


class Consulta:
    def __init__(self, registro, tabela):
        self.registro, self.tabela = registro, tabela

    def update(self, dados):
        self.registro.append((self.tabela, dados))
        return self

    def eq(self, *_):
        return self

    def execute(self):
        return self


class ClienteFalso:
    def __init__(self):
        self.updates = []

    def table(self, nome):
        return Consulta(self.updates, nome)


@pytest.fixture
def gerente(monkeypatch):
    perms = {"relatorio.aprovar", "parecer.alterar"}
    monkeypatch.setattr(login, "usuario_logado", lambda: {"id": "g", "permissoes": perms})
    monkeypatch.setattr(repo, "exigir_permissao", lambda c: None if c in perms else pytest.fail(f"sem {c}"))
    return perms


REL = {"id_relatorio": 1, "parecer_final": None, "parecer_sugerido": "Os resultados atendem."}


def test_aprovar_sem_mudar_o_texto_nao_manda_parecer_final(gerente):
    sb = ClienteFalso()
    repo.aprovar(sb, REL, " Os resultados atendem. ", "favoravel", {"diagnostico": "  "})
    [(tabela, dados)] = sb.updates
    assert tabela == "relatorio"
    assert dados == {
        "status_relatorio": "aprovado",
        "parecer_conclusivo": "favoravel",
        "diagnostico": None,
        "recomendacao": None,
        "sugestao": None,
    }  # o banco copia o sugerido para o final


def test_aprovar_mudando_o_texto_exige_parecer_alterar(gerente, monkeypatch):
    sb = ClienteFalso()
    repo.aprovar(sb, REL, "Atendem, com ressalva.", "favoravel", {})
    assert sb.updates[0][1]["parecer_final"] == "Atendem, com ressalva."
    gerente.discard("parecer.alterar")
    with pytest.raises(BaseException, match="sem parecer.alterar"):
        repo.aprovar(ClienteFalso(), REL, "Outro texto", "favoravel", {})


@pytest.mark.parametrize(("texto", "conclusivo", "erro"), [("  ", "favoravel", "vazio"), ("x", "talvez", "conclusão")])
def test_aprovar_valida(gerente, texto, conclusivo, erro):
    with pytest.raises(ErroNegocio, match=erro):
        repo.aprovar(ClienteFalso(), REL, texto, conclusivo, {})


def test_devolver_exige_observacao(gerente):
    with pytest.raises(ErroNegocio, match="rever"):
        repo.devolver(ClienteFalso(), 1, " ")
    sb = ClienteFalso()
    repo.devolver(sb, 1, " Revisar a classe ")
    assert sb.updates == [
        ("relatorio", {"status_relatorio": "em_conferencia", "observacao_devolucao": "Revisar a classe"})
    ]
