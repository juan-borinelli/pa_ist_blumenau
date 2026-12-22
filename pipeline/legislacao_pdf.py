"""UC12 · Importação de legislação a partir do relatório "Ensaios da Legislação" do UltraLIMS (PDF).

O relatório lista, para UMA legislação + matriz + origem, cada ensaio (pelo código) com classe, mínimo e
máximo permitidos e unidade. A tabela não tem grade: as colunas saem da posição das palavras.

Leitura do relatório (docs/06-decisoes.md, perguntas 15 e 16):
- 0 é campo vazio: mín 0 e máx 15 -> "até 15"; mín 0,2 e máx 0 -> "mínimo de 0,2"; mín 6 e máx 9 -> faixa.
- 0 e 0 -> sem limite (o UltraLIMS registra "nao tem legislacao" nesse caso): não vira critério.
- máx 0,000001 em Aus/Pres -> "Ausente" só se o usuário confirmar.
- O relatório não traz o operador: usa-se "até"/"mínimo de" (≤ e ≥).
Nada é descartado em silêncio: linha não lida, sem limite, conflito e unidade desconhecida aparecem na prévia.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from pipeline.arquivo import ArquivoInvalido, validar_pdf
from pipeline.numeros import decimal_para_texto_br
from pipeline.regulatorio import NovoCriterio, limite_do_banco
from pipeline.unidades import CatalogoUnidades, chave_unidade

PAGINAS_MAXIMAS = 50
# Tetos da leitura isolada (pipeline/pdf_isolado.py). Os PDFs reais do UltraLIMS têm até 5 páginas, ~3.100
# caracteres por página e ~250 KB de conteúdo descompactado; são lidos em ~0,3 s.
CARACTERES_POR_PAGINA = 20_000
DESCOMPACTADO_MAXIMO_PDF = 50 * 1024 * 1024
MEMORIA_MAXIMA_PDF = 1024 * 1024 * 1024  # RLIMIT_AS do processo filho (Linux)
TEMPO_MAXIMO_PDF = 30.0  # segundos
_SCRIPT_ISOLADO = Path(__file__).with_name("pdf_isolado.py")
_MSG_ILEGIVEL = "Não foi possível ler o PDF. Exporte de novo do UltraLIMS."
AUSENTE_CODIFICADO = Decimal("0.000001")
_NUMERO_PDF = re.compile(r"^\d+(?:\.\d+)?$")
_CABECALHO = re.compile(r"Legislação:\s*(?P<leg>.+?)\s+Matriz:\s*(?P<mat>.+?)\s+Origem Amostra:\s*(?P<ori>.+)$")


@dataclass(frozen=True)
class LinhaPdf:
    codigo: str
    descricao: str
    classe: str | None  # None = "Sem classe"
    minimo: Decimal
    maximo: Decimal
    unidade: str
    pagina: int


@dataclass
class RelatorioLegislacao:
    legislacao: str
    matriz: str
    origem: str
    linhas: list[LinhaPdf] = field(default_factory=list)
    nao_lidas: list[str] = field(default_factory=list)  # "página 2: código 7273 sem mínimo/máximo legível"


def normalizar(texto: str | None) -> str:
    """Sem acento, minúsculo, espaços simples: para casar nomes do PDF com o cadastro."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().lower()


def _classe(texto: str) -> str | None:
    return None if normalizar(texto) in ("", "sem classe") else texto.strip()


# ---------------------------------------------------------------------------
# Leitura do PDF
# ---------------------------------------------------------------------------
def ler_relatorio_legislacao(conteudo: bytes, nome_arquivo: str) -> RelatorioLegislacao:
    validar_pdf(conteudo, nome_arquivo)
    return interpretar_paginas(extrair_paginas(conteudo))


def extrair_paginas(conteudo: bytes) -> list[tuple[str, list[dict]]]:
    """Texto e palavras de cada página, lidos num processo separado com tetos (auditoria 21/12, achado 15).

    O pdfminer descompacta sem limite; um PDF pequeno pode virar GB. No processo filho, o que estourar
    derruba só ele: o Streamlit, que é de todos os usuários, continua de pé.
    """
    comando = [
        sys.executable,
        "-I",  # isolado: não lê o diretório atual nem variáveis PYTHON*
        str(_SCRIPT_ISOLADO),
        str(PAGINAS_MAXIMAS),
        str(CARACTERES_POR_PAGINA),
        str(DESCOMPACTADO_MAXIMO_PDF),
        str(MEMORIA_MAXIMA_PDF),
    ]
    try:
        # comando fixo (Python do app + script do projeto + números); o PDF entra só pelo stdin
        processo = subprocess.run(  # noqa: S603
            comando, input=conteudo, capture_output=True, timeout=TEMPO_MAXIMO_PDF, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise ArquivoInvalido("O PDF demorou demais para ser lido. Exporte de novo do UltraLIMS.") from exc
    try:
        resposta = json.loads(processo.stdout)
    except ValueError as exc:  # processo morto (memória) ou saída vazia
        raise ArquivoInvalido(_MSG_ILEGIVEL) from exc
    erro = resposta.get("erro")
    if erro == "paginas":
        raise ArquivoInvalido(f"PDF com mais de {PAGINAS_MAXIMAS} páginas.")
    if erro in ("descompactado", "memoria"):
        raise ArquivoInvalido("O PDF tem conteúdo grande demais para um relatório de legislação.")
    if erro == "caracteres":
        raise ArquivoInvalido("Uma página do PDF tem texto demais para um relatório de legislação.")
    if erro or "paginas" not in resposta:
        raise ArquivoInvalido(_MSG_ILEGIVEL)
    return [(texto, palavras) for texto, palavras in resposta["paginas"]]


def interpretar_paginas(paginas: Sequence[tuple[str, list[dict]]]) -> RelatorioLegislacao:
    """Recebe (texto, palavras com x0/x1/top/bottom) de cada página. Separado para testar sem PDF."""
    if not paginas or "Ensaios da Legislação" not in paginas[0][0]:
        raise ArquivoInvalido("Este PDF não é o relatório 'Ensaios da Legislação' do UltraLIMS.")
    cab = next((m for linha in paginas[0][0].splitlines() if (m := _CABECALHO.search(linha.strip()))), None)
    if cab is None:
        raise ArquivoInvalido("Não encontrei legislação, matriz e origem no cabeçalho do PDF.")
    rel = RelatorioLegislacao(cab["leg"].strip(), cab["mat"].strip(), cab["ori"].strip())
    for numero, (_, palavras) in enumerate(paginas, start=1):
        _ler_tabela(palavras, numero, rel)
    if not rel.linhas and not rel.nao_lidas:
        raise ArquivoInvalido("O PDF não tem nenhuma linha de ensaio.")
    return rel


def _centro(w: Mapping) -> float:
    return (w["x0"] + w["x1"]) / 2


def _meio(w: Mapping) -> float:
    return (w["top"] + w["bottom"]) / 2


def _distribuir_descricao(palavras: list[dict], linhas: list[dict]) -> None:
    """A célula é centralizada na vertical: o bloco de linhas da descrição tem o meio na altura do código.
    Assim uma descrição de 4 linhas não empresta a primeira linha para o ensaio de cima."""
    alturas: list[float] = []
    for w in sorted(palavras, key=_meio):
        if not alturas or _meio(w) - alturas[-1] > 1.5:
            alturas.append(_meio(w))
    por_altura = {a: [w for w in palavras if abs(_meio(w) - a) <= 1.5] for a in alturas}
    i = 0
    for linha in linhas:
        if i >= len(alturas) or alturas[i] > linha["y"] + 2:
            continue  # ensaio sem descrição: a validação acusa
        fim = i
        while fim + 1 < len(alturas) and (alturas[i] + alturas[fim]) / 2 < linha["y"] - 1:
            fim += 1
        for a in alturas[i : fim + 1]:
            linha["cols"][1].extend(por_altura[a])
        i = fim + 1
    for a in alturas[i:]:  # sobra (não deveria): vai para o ensaio mais próximo, para não sumir
        min(linhas, key=lambda linha: abs(linha["y"] - a))["cols"][1].extend(por_altura[a])


def _ler_tabela(palavras: list[dict], pagina: int, rel: RelatorioLegislacao) -> None:
    def achar(texto: str) -> list[dict]:
        return [w for w in palavras if w["text"] == texto]

    ensaio, descricao, classe, un = achar("Ensaio"), achar("Descrição"), achar("Classe"), achar("Un")
    valor, permitido = achar("Valor"), achar("permitido")
    if not (ensaio and descricao and classe and un and len(valor) == 2 and permitido):
        rel.nao_lidas.append(f"página {pagina}: cabeçalho da tabela não encontrado")
        return

    def titulo(w: dict, seguinte: str) -> float:
        """Centro do título inteiro ('Classe Legislação', 'Un Medida'), não só da primeira palavra."""
        par = [p for p in achar(seguinte) if abs(p["top"] - w["top"]) < 2 and p["x0"] > w["x0"]]
        return (w["x0"] + par[0]["x1"]) / 2 if par else _centro(w)

    # colunas: Ensaio, Descrição, Classe, Mín, Máx, Unidade
    centros = [_centro(ensaio[0]), _centro(descricao[0]), titulo(classe[0], "Legislação")]
    centros += sorted(_centro(w) for w in valor) + [titulo(un[0], "Medida")]
    topo = max(w["bottom"] for w in permitido)
    rodape = min([w["top"] for w in achar("Software")] + [float("inf")])
    corpo = [w for w in palavras if topo < w["top"] and w["bottom"] < rodape]
    fim_codigo, fim_descricao = (centros[0] + centros[1]) / 2, (centros[1] + centros[2]) / 2

    ancoras = sorted((w for w in corpo if w["x1"] <= fim_codigo + 5 and w["text"].isdigit()), key=lambda w: w["top"])
    if not ancoras:
        return
    linhas = [{"y": _meio(a), "codigo": a, "cols": [[] for _ in range(6)]} for a in ancoras]
    da_descricao = []
    for w in corpo:
        if any(w is linha["codigo"] for linha in linhas):
            continue
        if _centro(w) < fim_descricao:
            da_descricao.append(w)
            continue
        alvo = min(linhas, key=lambda linha: abs(linha["y"] - _meio(w)))
        alvo["cols"][min(range(2, 6), key=lambda i: abs(_centro(w) - centros[i]))].append(w)
    _distribuir_descricao(da_descricao, linhas)

    for linha in linhas:
        texto = [
            " ".join(w["text"] for w in sorted(c, key=lambda w: (round(w["top"]), w["x0"]))) for c in linha["cols"]
        ]
        codigo = linha["codigo"]["text"]
        minimo, maximo = texto[3], texto[4]
        if not (_NUMERO_PDF.match(minimo) and _NUMERO_PDF.match(maximo)) or not texto[1]:
            rel.nao_lidas.append(f"página {pagina}: ensaio {codigo} com colunas ilegíveis")
            continue
        rel.linhas.append(
            LinhaPdf(codigo, texto[1], _classe(texto[2]), Decimal(minimo), Decimal(maximo), texto[5], pagina)
        )


# ---------------------------------------------------------------------------
# Do relatório ao VMP
# ---------------------------------------------------------------------------
def _br(valor: Decimal) -> str:
    v = valor.normalize()
    return decimal_para_texto_br(v.quantize(Decimal(1)) if v == v.to_integral() else v)


def e_aus_pres(unidade: str) -> bool:
    return chave_unidade(unidade).startswith("aus/pres")


def vmp_da_linha(linha: LinhaPdf, ausente_confirmado: bool) -> tuple[str, str | None]:
    """(situação, texto do VMP). Situação: limite | sem_limite | ausente_a_confirmar | faixa_invertida."""
    mn, mx = linha.minimo, linha.maximo
    if e_aus_pres(linha.unidade) and mn == 0 and mx == AUSENTE_CODIFICADO:
        return ("limite", "Ausente") if ausente_confirmado else ("ausente_a_confirmar", None)
    if mn == 0 and mx == 0:
        return "sem_limite", None
    if mn == 0:
        return "limite", f"até {_br(mx)}"
    if mx == 0:
        return "limite", f"mínimo de {_br(mn)}"
    if mn > mx:
        return "faixa_invertida", None
    return "limite", f"de {_br(mn)} a {_br(mx)}"


# ---------------------------------------------------------------------------
# Plano de importação (prévia)
# ---------------------------------------------------------------------------
STATUS = {
    "novo": "Novo critério",
    "nova_versao": "Limite mudou: nova versão",
    "igual": "Igual ao cadastrado",
    "sem_limite": "Sem limite no PDF (0 e 0): não vira critério",
    "a_confirmar": "Aus/Pres: confirme 'Ausente'",
    "conflito": "Conflito: escolha a linha válida",
    "ignorado": "Não importar (escolha do usuário)",
    "bloqueado": "Não pode ser importado",
}
IMPORTAVEIS = ("novo", "nova_versao")


@dataclass(frozen=True)
class Variante:
    linha: LinhaPdf
    repeticoes: int

    def rotulo(self) -> str:
        un = self.linha.unidade or "sem unidade"
        return f"mín {_br(self.linha.minimo)} · máx {_br(self.linha.maximo)} {un} (página {self.linha.pagina})"


@dataclass(frozen=True)
class ItemPlano:
    chave: str  # código|classe normalizada: identifica o grupo para a escolha de conflito
    codigo: str
    descricao: str
    classe: str | None
    status: str
    motivo: str = ""
    texto_vmp: str | None = None
    unidade: str = ""
    id_unidade: int | None = None
    ensaio_novo: bool = False
    id_criterio_anterior: int | None = None
    repeticoes: int = 1
    variantes: tuple[Variante, ...] = ()


@dataclass(frozen=True)
class ContextoImportacao:
    id_legislacao: int | None  # None = legislação nova
    id_matriz: int | None
    id_origem: int | None
    vigencia_inicio: date
    unidades: CatalogoUnidades
    ensaio_por_codigo: Mapping[str, Mapping] = field(default_factory=dict)  # id_ensaio
    classe_por_nome: Mapping[str, int] = field(default_factory=dict)  # normalizar(nome) -> id_classe
    criterios: Sequence[Mapping] = ()  # criterio_regulatorio da legislação
    ausente_confirmado: bool = False
    escolhas: Mapping[str, int | None] = field(default_factory=dict)  # chave -> índice da variante ou None


def _variantes(linhas: list[LinhaPdf], unidades: CatalogoUnidades) -> list[Variante]:
    """Linhas repetidas (mesmo limite e mesma unidade, inclusive 'ug/L' = 'µg/L') viram uma só."""
    grupos: dict[tuple, list[LinhaPdf]] = {}
    for linha in linhas:
        un = unidades.resolver(linha.unidade) or chave_unidade(linha.unidade)
        grupos.setdefault((linha.minimo, linha.maximo, un), []).append(linha)
    return [Variante(ls[0], len(ls)) for ls in grupos.values()]


def _vigente_em(c: Mapping, dia: date) -> bool:
    fim = c.get("vigencia_fim")
    return date.fromisoformat(str(c["vigencia_inicio"])) <= dia and (fim is None or date.fromisoformat(str(fim)) >= dia)


def planejar_importacao(rel: RelatorioLegislacao, ctx: ContextoImportacao) -> list[ItemPlano]:
    grupos: dict[str, list[LinhaPdf]] = {}
    for linha in rel.linhas:
        grupos.setdefault(f"{linha.codigo}|{normalizar(linha.classe)}", []).append(linha)
    return [_planejar_grupo(chave, linhas, ctx) for chave, linhas in grupos.items()]


def _planejar_grupo(chave: str, linhas: list[LinhaPdf], ctx: ContextoImportacao) -> ItemPlano:
    primeira = linhas[0]
    base = dict(chave=chave, codigo=primeira.codigo, descricao=primeira.descricao, classe=primeira.classe)
    variantes = _variantes(linhas, ctx.unidades)
    if len(variantes) > 1:
        if chave not in ctx.escolhas:
            return ItemPlano(
                **base, status="conflito", variantes=tuple(variantes),
                motivo=f"O PDF traz {len(variantes)} limites diferentes para o mesmo ensaio e classe.",
            )  # fmt: skip
        indice = ctx.escolhas[chave]
        if indice is None:
            return ItemPlano(**base, status="ignorado", variantes=tuple(variantes))
        escolhida = variantes[indice]
    else:
        escolhida = variantes[0]
    linha = escolhida.linha
    item = dict(
        base, unidade=linha.unidade, repeticoes=len(linhas), variantes=tuple(variantes) if len(variantes) > 1 else ()
    )

    situacao, texto_vmp = vmp_da_linha(linha, ctx.ausente_confirmado)
    if situacao == "sem_limite":
        return ItemPlano(**item, status="sem_limite")
    if situacao == "ausente_a_confirmar":
        return ItemPlano(**item, status="a_confirmar", motivo="Máximo 0,000001 em Aus/Pres (pergunta 16).")
    if situacao == "faixa_invertida":
        return ItemPlano(**item, status="bloqueado", motivo="Mínimo maior que o máximo.")

    id_unidade = ctx.unidades.resolver(linha.unidade)
    item |= dict(texto_vmp=texto_vmp, id_unidade=id_unidade)
    if id_unidade is None:
        return ItemPlano(
            **item, status="bloqueado",
            motivo=f"Unidade '{linha.unidade or 'vazia'}' não cadastrada: cadastre a unidade ou um apelido no "
            "Catálogo (UC10) e envie o PDF de novo.",
        )  # fmt: skip

    ensaio = ctx.ensaio_por_codigo.get(linha.codigo)
    if ensaio is None:
        return ItemPlano(**item, status="novo", ensaio_novo=True)
    id_classe = ctx.classe_por_nome.get(normalizar(linha.classe)) if linha.classe else None
    if ctx.id_legislacao is None or (linha.classe and id_classe is None):
        return ItemPlano(**item, status="novo")

    novo = NovoCriterio(
        ctx.id_legislacao, id_classe, ensaio["id_ensaio"], ctx.id_matriz, ctx.id_origem, id_unidade,
        texto_vmp or "", ctx.vigencia_inicio,
    )  # fmt: skip
    mesmos = [
        c for c in ctx.criterios
        if c["ativo"] and (c["id_classe"], c["id_ensaio"], c["id_matriz"], c["id_origem"])
        == (id_classe, ensaio["id_ensaio"], ctx.id_matriz, ctx.id_origem)
    ]  # fmt: skip
    atual = next((c for c in mesmos if _vigente_em(c, ctx.vigencia_inicio)), None)
    futuro = next((c for c in mesmos if date.fromisoformat(str(c["vigencia_inicio"])) > ctx.vigencia_inicio), None)
    if futuro is not None:
        inicio_futuro = date.fromisoformat(str(futuro["vigencia_inicio"])).strftime("%d/%m/%Y")
        return ItemPlano(
            **item, status="bloqueado", motivo=f"Já existe critério com vigência a partir de {inicio_futuro}."
        )
    if atual is None:
        return ItemPlano(**item, status="novo")
    if limite_do_banco(atual) == novo.limite():
        return ItemPlano(**item, status="igual")
    if date.fromisoformat(str(atual["vigencia_inicio"])) >= ctx.vigencia_inicio:
        return ItemPlano(
            **item, status="bloqueado",
            motivo="Já existe critério diferente começando nesta data: escolha um início de vigência posterior.",
        )  # fmt: skip
    return ItemPlano(**item, status="nova_versao", id_criterio_anterior=atual["id_criterio"])


def payload_importacao(
    itens: Sequence[ItemPlano],
    ctx: ContextoImportacao,
    legislacao: Mapping[str, object],
) -> dict[str, object]:
    """Corpo da função importar_legislacao_pdf (migration 0020). `legislacao` = id ou dados da nova."""
    importar = [i for i in itens if i.status in IMPORTAVEIS]
    classes = sorted({i.classe for i in importar if i.classe and normalizar(i.classe) not in ctx.classe_por_nome})
    ensaios, vistos = [], set()
    for i in importar:
        if i.ensaio_novo and i.codigo not in vistos:
            vistos.add(i.codigo)
            ensaios.append({"codigo_ensaio": i.codigo, "descricao": i.descricao, "id_unidade": i.id_unidade})
    criterios = []
    for i in importar:
        c = NovoCriterio(
            0, None, 0, ctx.id_matriz, ctx.id_origem, i.id_unidade or 0, i.texto_vmp or "", ctx.vigencia_inicio
        ).para_banco()
        for k in ("id_legislacao", "id_classe", "id_ensaio"):
            del c[k]
        criterios.append(
            c | {"codigo_ensaio": i.codigo, "classe": i.classe, "id_criterio_anterior": i.id_criterio_anterior}
        )
    return {"legislacao": dict(legislacao), "classes": classes, "ensaios": ensaios, "criterios": criterios}


def sugerir(nome_pdf: str, opcoes: Mapping[int, str]) -> int | None:
    """id cujo nome normalizado é igual ao do PDF, ou que começa igual (ex.: 'Água Superficial (Água doce)')."""
    alvo = normalizar(nome_pdf)
    for i, nome in opcoes.items():
        if normalizar(nome) == alvo:
            return i
    candidatos = [
        i for i, nome in opcoes.items() if alvo.startswith(normalizar(nome)) or normalizar(nome).startswith(alvo)
    ]
    return candidatos[0] if len(candidatos) == 1 else None
