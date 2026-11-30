# Pipeline de dados

Versão de 21/11/2026. Especificação para implementar o pacote `pipeline/`. Ele não importa `streamlit`: recebe bytes ou DataFrames e devolve DataFrames e objetos simples, testáveis com `pytest`. Regra de ouro: a mesma entrada gera sempre o mesmo resultado.

## Visão geral

| Etapa | Módulo | Entrada → saída | Automação |
| --- | --- | --- | --- |
| 1. Validar arquivo | `pipeline/arquivo.py` | bytes → workbook | A1 |
| 2. Detectar layout e adaptar | `pipeline/layouts.py` | workbook → formato canônico (longo) | A1 |
| 3. Validar esquema | `pipeline/esquema.py` | canônico → canônico + pendências | A1 |
| 4. Classificar ensaios | `pipeline/classificacao.py` | código do ensaio → categoria; coordenadas (antes de interpretar: "S" e "lat,long" não passam pelo interpretador) | A3 |
| 5. Interpretar valores | `pipeline/valores.py` | `resultado_original` → operador, número, texto, status | A2 |
| 6. Vincular | `pipeline/vinculo.py` | ensaio → cadastro, unidade → cadastro; amostra → **sugestão** de ponto (o técnico confirma no painel de vínculo) | A1 + UC03 |
| 7. Prévia | app | tudo acima, em memória, mostrado ao técnico | UC02 |
| 8. Gravar | `repositorio/` | confirmação → lote, amostras, resultados, pendências | UC02 |
| 9. Avaliar | `pipeline/conformidade.py` | resultado × critério → status | A5 |
| 10. Parecer | `pipeline/parecer.py` | avaliações → texto sugerido | A6 |
| 11. Desvio | `pipeline/historico.py` | resultado + histórico → alerta | A7 |
| 12. Correlação | `pipeline/correlacao.py` | resultados da amostra → avisos | A8 |

As etapas 1 a 7 rodam em UC02 (técnico). As etapas 9 a 12 rodam em UC05 (coordenador libera o lote) e de novo em UC06 sempre que uma legislação for trocada.

## Layouts de entrada (UltraLIMS)

O layout é detectado pelo cabeçalho. Qualquer outro cabeçalho é recusado com mensagem clara.

| Layout | Arquivo de exemplo | Forma | Cabeçalho que identifica |
| --- | --- | --- | --- |
| `amostra_resultado` | `tela_amostra_resultado.xlsx` | Largo: 1 linha por amostra, 1 coluna por ensaio (`"794 - pH"`) | `Código Amostra`, `Código Amostra Externo`, `Data Coleta`, `Data Conclusão` |
| `expedicao` | `Tela_Expedição.xlsx` | Longo: 1 linha por resultado | `Código Amostra Interno`, `Código Ensaio`, `Resultado`, `Un Med Trab`, `VMP`, `Un Med Legis` |

### Formato canônico (saída dos adaptadores)

| Coluna | Tipo | `amostra_resultado` | `expedicao` |
| --- | --- | --- | --- |
| `codigo_amostra` | str | Código Amostra | Código Amostra Interno |
| `codigo_externo` | str | Código Amostra Externo | Código Amostra Externo |
| `descricao_ponto` | str \| None | — | Descrição Ponto |
| `data_coleta` | datetime \| None | Data Coleta | — |
| `data_conclusao_amostra` | datetime \| None | Data Conclusão | — |
| `codigo_ensaio` | str | parte antes de `" - "` no nome da coluna | Código Ensaio |
| `descricao_ensaio` | str | parte depois de `" - "` (pode vir vazia) | Descrição Ensaio |
| `resultado_original` | str \| float \| int | célula | Resultado |
| `unidade_trabalho` | str \| None | — (vem do cadastro do ensaio) | Un Med Trab |
| `lq` | Decimal \| None | — | L.Q. |
| `data_inicio_ensaio`, `data_conclusao_ensaio` | date \| None | — | Data Início / Conclusão Ensaio |
| `status_ultralims` | str \| None | — | Status |
| `vmp_1..3`, `unidade_legis_1..3` | str \| None | — | VMP, VMP 2, VMP 3 e unidades |

Regras do adaptador largo:

- `melt` das colunas de ensaio; células vazias (`NaN`) são descartadas (o ensaio não foi pedido para aquela amostra). Isso é diferente do placeholder `________`, que é guardado como `sem_resultado`.
- O ensaio é identificado **sempre pelo código**. 24 colunas vêm com nome vazio (`"3586 - "`) e o mesmo nome aparece com códigos diferentes (pH: 793, 794, 1189, 1190; Pb: 226, 259, 3618; "VOC" agrupa 29 códigos).
- Não ler com `dtype=str`: a coluna mistura células numéricas (ponto decimal) e texto (vírgula decimal, ponto de milhar). O tipo da célula decide a interpretação.
- Datas em texto `dd/mm/aaaa hh:mm:ss`, convertidas com `dayfirst=True` para o fuso `America/Sao_Paulo`.

## Vínculo amostra → cliente e ponto (painel manual)

A exportação não traz cliente nem ponto por amostra (decisão de 21/11/2026). O vínculo é manual, com sugestão:

1. `pipeline/vinculo.py` normaliza o texto disponível (descrição do ponto na expedição; no layout largo, nada) e procura em `ponto_alias`. Encontrou: sugere. Não encontrou: amostra fica sem ponto, com pendência `amostra_sem_ponto`.
2. No painel (UC03), o técnico vê as amostras do lote numa tabela, filtra, seleciona várias e escolhe cliente → ponto. A gravação usa `vincular_amostras()`, que resolve as pendências.
3. O ponto preenche a origem/matriz padrão (necessária para escolher o critério) e as legislações padrão (A4).
4. Cada vínculo confirmado alimenta `ponto_alias` (`usos + 1`), melhorando a próxima sugestão.
5. Proteções: sugestão nunca é aplicada sem confirmação; quem vinculou fica registrado; o ponto não muda depois da liberação; o coordenador revisa o resumo amostra → cliente → ponto ao liberar (UC05).

## Validação de esquema (A1)

| Regra | Se falhar |
| --- | --- |
| Código da amostra no padrão `^[0-9]+(/[0-9]{4})?$` (`118420/2025` ou `67634`) | Linha recusada, listada na prévia |
| Mesmo código de amostra repetido com dados de cabeçalho diferentes | Pendência bloqueante |
| Datas interpretáveis; conclusão ≥ coleta | Pendência não bloqueante |
| Ano do código diferente do ano da coleta (ex.: `118420/2025` coletada em 2026) | Aviso, até o IST confirmar se é normal |
| Código de ensaio existe no cadastro | Ensaio criado como `pendente_revisao` + pendência `ensaio_desconhecido` (nível 2) |
| Amostra já aprovada no banco | Pendência bloqueante `amostra_ja_aprovada` |
| Arquivo com o mesmo hash já importado | Aviso na prévia |

## Os 16 formatos de valor (A2)

Medidos em `tela_amostra_resultado.xlsx`: 4.944 resultados não vazios, 16 formatos depois de tirar espaços. O `pipeline/valores.py` atual interpreta todos: 4.892 válidos, 51 sem resultado, 1 de controle de qualidade, nenhum não reconhecido. O tipo da célula vem primeiro: célula numérica do Excel usa ponto decimal; texto usa vírgula decimal e ponto de milhar.

| # | Formato (dígitos = 9) | Qtd. | Exemplo | Tipo da célula | Saída: operador / valor / texto / status |
| --- | --- | --- | --- | --- | --- |
| 1 | `<9,9` | 2.997 | `<0,50` | texto | `<` / 0,50 / — / valido |
| 2 | `9.9` | 1.364 | `4.61` | número | `=` / 4,61 / — / valido |
| 3 | `9` | 205 | `32` | número | `=` / 32 / — / valido |
| 4 | `<9` | 139 | `<25` | texto | `<` / 25 / — / valido |
| 5 | `Ausente` | 110 | `Ausente`, ` Ausente` | texto | `=` / — / Ausente / valido |
| 6 | `9.9,9` | 54 | ` 1.380,00` | texto | `=` / 1380,00 / — / valido |
| 7 | `________` | 51 | `________` | texto | — / — / — / sem_resultado (pendência) |
| 8 | `9.9.9` | 9 | ` 27.000.000` | texto | `=` / 27000000 / — / valido |
| 9 | `Sim` | 3 | ` Sim` | texto | `=` / — / Sim / valido |
| 10 | `-9.9` | 3 | `-27.7` | número | `=` / −27,7 / — / valido |
| 11 | `9.9.9.9` | 2 | ` 3.360.000.000` | texto | `=` / 3360000000 / — / valido |
| 12 | `Presente` | 2 | `Presente` | texto | `=` / — / Presente / valido |
| 13 | `9.9.9,9` | 2 | ` 13.000.000,0` | texto | `=` / 13000000,0 / — / valido |
| 14 | `>9.9.9.9` | 1 | `>2.500.000.000` | texto | `>` / 2500000000 / — / valido |
| 15 | texto de QC | 1 | `Resultado na carta controle de SVOC` | texto | — / — / — / nao_analitico (ignorado, conforme o IST) |
| 16 | `>9` | 1 | `>128` | texto | `>` / 128 / — / valido |

Formatos que aparecem só na `Tela_Expedição.xlsx` e também precisam de regra:

| Formato | Exemplo | Ensaio | Saída |
| --- | --- | --- | --- |
| `S` | `S` | 8437 Registro fotográfico | nao_analitico (metadado de campo) |
| `lat,long` | `-26.994307,-48.771248` | 8438 Coordenadas geográficas | nao_analitico + problema 3 abaixo |
| `<9,99` com unidade | `<8,00` µg/L | 6178 Trihalometanos | como o formato 1, + problema 1 |

Regras de implementação:

- Tirar espaços antes de tudo (4 formatos vêm com espaço no início).
- Texto numérico: regex `^(?P<op>[<>]?)\s*(?P<num>-?\d{1,3}(?:\.\d{3})+(?:,\d+)?|-?\d+(?:,\d+)?)$` (em `pipeline/numeros.py`); remover os pontos e trocar a vírgula por ponto. Texto com ponto decimal (`"4.61"`) é ambíguo e vira `nao_reconhecido`: nos arquivos reais, número com ponto decimal sempre vem como célula numérica.
- Usar `Decimal`, nunca `float`, do momento da leitura até a comparação. Célula numérica: `Decimal(str(valor))`.
- Qualitativos aceitos: Ausente, Presente, Sim, Não (comparação sem diferenciar maiúsculas; grava capitalizado).
- Tudo o que não casar vira `nao_reconhecido` + pendência `valor_nao_reconhecido` (nível 1). Nunca adivinhar.
- O valor original é sempre guardado em `resultado_original`, exatamente como veio.
- Os testes da pipeline usam esta tabela como casos parametrizados (um teste por linha).

## Classificação de ensaios (A3)

| Categoria | Códigos conhecidos | Tratamento |
| --- | --- | --- |
| `administrativo` | 11455, 11456, 11457, 11458 (descarte, R$ 25 a R$ 150) | Ignorado: não entra em avaliação nem em relatório |
| `controle_qualidade` | 16307 (Controle de qualidade SVOC) | Ignorado (resposta do IST) |
| `metadado_campo` | 8437 (Registro fotográfico), 8438 (Coordenadas geográficas) | Não avaliado; 8438 vai para o problema 3 |
| `analitico` | todos os outros | Avaliado se `avalia_conformidade` |

Os códigos ficam no cadastro (`seed.sql`), não no código Python. Um código novo de descarte é só um cadastro.

## Problema 1 · Unidade de trabalho diferente da unidade da legislação

**Caso real:** Trihalometanos (6178) medido em µg/L (`<8,00`), VMP da legislação `até 0,10` mg/L. Também: Condutividade em `µS` com legislação em `µS/cm`, e pH com unidade `-` ou vazia.

**O que o IST disse:** comparar unidades diferentes não é possível; a conversão automática não é necessária; e o relatório deve mostrar as unidades do cadastro do ensaio (escopo de acreditação).

**Solução em três camadas:**

1. **Grafia diferente da mesma unidade** (`ug/L` × `µg/L`, `µS/cm` × `us/cm`, `-` × adimensional): resolvida pela tabela `unidade_alias`. Ao comparar, as duas unidades são normalizadas pelo apelido; se viram a mesma, compara direto. Sem pendência.
2. **Unidades realmente diferentes, com conversão aprovada** (µg/L → mg/L, fator 0,001): o Gerente cadastra o fator em `conversao_unidade` (UC12). A pipeline converte **só para comparar**, grava o fator usado em `avaliacao_conformidade.fator_conversao` e o relatório continua mostrando `<8,00 µg/L`. No exemplo: 8,00 × 0,001 = 0,008 mg/L ≤ 0,10, então atende.
3. **Unidades diferentes sem conversão cadastrada:** status `nao_avaliavel` (motivo: "unidade do ensaio µg/L diferente da legislação mg/L") e pendência bloqueante `unidade_divergente` de nível 3. O item aparece em destaque na conferência (UC06).

O caso `µS` × `µS/cm` não deve virar apelido sem confirmação: µS é condutância e µS/cm é condutividade. Provavelmente é só a grafia do UltraLIMS, mas quem decide é o IST.

**Pergunta para o IST:** a camada 2 (conversão cadastrada e aprovada, usada só na comparação) atende? Ela respeita as duas condições: mesma unidade na comparação e unidade do cadastro no relatório. Se a resposta for não, a camada 3 vale para todos os casos.

## Problema 2 · VMP como texto

**VMP = Valor Máximo Permitido**: o limite que a legislação fixa para o parâmetro, como o UltraLIMS mostra nas colunas `VMP`, `VMP 2` e `VMP 3` (uma por legislação selecionada). Apesar do nome, pode ser uma faixa (pH "de 6,00 a 9,00"), um mínimo ou um qualitativo ("Ausente").

**Casos reais:** `até 15,00`, `até 0,10`, `até 200,00`, `de 6,00 a 9,00`, `N.A`, e na tela de conferência `Até 120,0mg/L ou remoção de 60%`, `PA` e `Não Cadastrado`.

**Solução:** um interpretador único, `pipeline/vmp.py`, que converte o texto em critério estruturado. Ele é usado em dois lugares:

- **UC12 (cadastro de critério):** o Gerente pode digitar o VMP como está na lei. O sistema mostra a interpretação ("máximo ≤ 15,00") antes de salvar e grava o texto original em `criterio_regulatorio.texto_vmp`.
- **Importação do layout `expedicao`:** o VMP exportado é comparado com o critério cadastrado. Isso detecta cadastro desatualizado sem depender de ninguém lembrar.

| Texto | Interpretação |
| --- | --- |
| `até X` | `maximo`, `valor_max = X`, `max_estrito = false` (≤) |
| `inferior a X`, `menor que X`, `< X` | `maximo`, `max_estrito = true` (<) |
| `de A a B`, `entre A e B` | `faixa`, A ≤ v ≤ B |
| `mínimo de X`, `no mínimo X`, `≥ X` | `minimo`, `min_estrito = false` |
| `superior a X`, `maior que X` | `minimo`, `min_estrito = true` |
| `Ausente`, `ausência` | `qualitativo`, `valor_qualitativo = 'Ausente'` |
| `X ou remoção de Y%` | `composto`: no MVP, avaliação `nao_avaliavel` com motivo |
| `N.A`, `NA`, `Não Cadastrado`, vazio | sem limite para essa legislação |
| `PA` | **Desconhecido: perguntar ao IST** (pode ser "Padrão Ausente"). Até lá, não interpretar |
| qualquer outro | erro de interpretação; o Gerente cadastra manualmente |

Números seguem a mesma regra dos resultados em texto (vírgula decimal, ponto de milhar). Unidade colada ao número (`120,0mg/L`) é separada e conferida com a unidade do critério.

**Verificação cruzada na importação (`expedicao`):**

| Situação | Resultado |
| --- | --- |
| VMP exportado igual ao critério cadastrado | Nada |
| VMP exportado diferente do critério | Pendência `vmp_divergente` (nível 3, bloqueante) |
| VMP exportado com limite, sem critério cadastrado | Pendência `criterio_faltante` (nível 3, bloqueante) |
| VMP exportado `N.A` e critério cadastrado | Aviso (talvez a legislação selecionada no UltraLIMS seja outra) |

Para a verificação, a legislação da coluna VMP precisa ser conhecida. A exportação não diz qual legislação gerou cada VMP. **Pergunta para o IST:** dá para incluir o nome da legislação e da classe na exportação de expedição?

## Problema 3 · Coordenadas geográficas lançadas como resultado de ensaio

**Caso real:** ensaio 8438 com resultado `-26.994307,-48.771248` (texto, ponto decimal e vírgula separando latitude e longitude), uma vez por amostra.

**Solução:**

1. A3 classifica o 8438 como `metadado_campo`: não é avaliado, não aparece no relatório e o resultado é gravado como `(coordenada)` com status `nao_analitico`. A coordenada vai para `amostra.coordenada_coleta` até o vínculo (UC03), que faz a comparação abaixo e apaga o valor.
2. A pipeline extrai latitude e longitude com a regex `^\s*(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)\s*$` e valida o intervalo (−90 a 90, −180 a 180). Como verificação de sanidade, avisa se cair fora de Santa Catarina (latitude −29,4 a −25,9; longitude −53,9 a −48,3).
3. Compara com o ponto de coleta da amostra:

| Situação do ponto | Ação |
| --- | --- |
| Ponto sem coordenadas | Pendência `coordenada_divergente` (nível 2, não bloqueante) sugerindo preencher; o coordenador aceita no UC09 |
| Distância até `coordenada_tolerancia_m` (100 m) | Nada |
| Distância maior | Pendência `coordenada_divergente` (nível 2, não bloqueante): pode ser coleta no ponto errado ou cadastro errado |

4. A coordenada fica guardada só no cadastro do ponto. Na pendência, o valor original fica em `valor_original` e o job A10 apaga 30 dias depois de resolvida (minimização, LGPD).
5. Distância calculada por haversine.

## Duplicidade de níveis na Portaria SES 1468/2022 (decisão)

**Situação:** o exemplo de legislação traz o mesmo analito com dois códigos de ensaio e o mesmo limite: Propanil (431 e 15191), Propiconazol (4135 e 15192), Glifosato + AMPA (877 e 15202), Terbufos (436 e 15208), Piraclostrobina (4133 e 15188). Há grafias diferentes (Pendimetalina e Pendimentalina; Paration-Metil e Parationa Metílica) e unidades diferentes (`ug/L` e `µg/L`).

**Decisão (21/11/2026):** não é erro de digitação; são cadastros distintos do mesmo analito (provavelmente método ou laboratório diferentes).

- Um critério por código de ensaio. Os dois códigos ficam cadastrados, porque os resultados chegam ligados ao código.
- `ensaio.analito` agrupa os códigos do mesmo parâmetro, com nome normalizado (sem acento, minúsculo, grafia corrigida). O histórico (A7) e a correlação (A8) usam o analito, não o código.
- Unidades normalizadas por `unidade_alias`.
- Ao salvar um critério (UC12), o sistema avisa quando o mesmo analito tem limites diferentes na mesma legislação, classe, matriz e origem: pendência `limite_conflitante`. Limites iguais não geram aviso.
- **Pergunta para o IST:** por que existem os dois códigos? (resposta não bloqueia a implementação)

## Avaliação de conformidade (A5)

**Escolha do critério** para um resultado, em cada legislação do relatório:

1. Mesma legislação e mesmo ensaio, `ativo`.
2. Vigente na **data da coleta** da amostra (não na data de hoje).
3. Mesma classe; critério sem classe vale quando a legislação é "Sem classe".
4. Mais específico vence: matriz e origem iguais > só matriz igual > só origem igual > geral.
5. Nenhum critério: status `sem_criterio` (informativo).

**Comparação** (funções `dentro_do_maximo` e `dentro_do_minimo`, já testadas no documento de arquitetura):

| Resultado | Limite | Status |
| --- | --- | --- |
| `= x` | ≤ máx, ≥ mín (ou <, > se estrito) | atende ou nao_atende |
| `< x` (abaixo do LQ) | máximo ≥ x | atende |
| `< x` | máximo < x | **inconclusivo**: LQ acima do limite legal |
| `> x` | máximo ≤ x | nao_atende |
| `> x` | máximo > x | inconclusivo |
| Ausente | numérico | tratado como 0 (resposta do IST) |
| texto | qualitativo ("Ausente") | atende se igual, sem diferenciar maiúsculas |
| número (`<1`, `= 0`) | qualitativo | nao_avaliavel (não adivinhar; pergunta 13 ao IST) |
| texto (`Presente`, `Sim`) | numérico | nao_avaliavel |
| qualquer | `composto` | nao_avaliavel (MVP) |
| unidade diferente sem conversão | qualquer | nao_avaliavel + pendência |

Cada avaliação grava `limite_aplicado` (o critério em JSON, via `conformidade.limite_aplicado()`, com números como texto) e `versao_pipeline`.

## Parecer sugerido (A6)

Padrão único para todas as classes (resposta do IST), com as exceções por legislação:

| Situação | Texto |
| --- | --- |
| Tudo atende | "Os resultados atendem às especificações aplicadas neste documento." |
| Exceções em uma legislação | "Os resultados atendem às especificações aplicadas neste documento, exceto para o parâmetro DBO (CONSEMA nº 299)." |
| Exceções em várias | "..., exceto para os parâmetros DBO (CONSEMA nº 299) e Zinco total (CONAMA 430/2011)." |
| Algum inconclusivo ou não avaliável | Mesmo texto + "Os parâmetros X não puderam ser avaliados automaticamente." (o coordenador revisa) |

`parecer_conclusivo`: `favoravel` se tudo atende; `desfavoravel` se há `nao_atende`; `inconclusivo` se só sobram inconclusivos ou não avaliáveis.

## Desvio histórico (A7)

- Histórico: mesmo ponto + mesmo **analito**, últimos `desvio_meses` (6), limitado aos últimos `desvio_max_resultados` (6) para pontos com coleta frequente. Função `historico_ponto_analito` no banco.
- Só resultados `=` entram na estatística. Valores `<LQ` e `>` ficam de fora (o valor real é desconhecido). Mínimo `desvio_min_historico` (3) valores; abaixo disso, sem alerta.
- Só amostras **aprovadas** entram na estatística (média, desvio, faixa de alerta e tendência do UC08). Amostras em conferência ou conferidas aparecem no gráfico do UC08 como ponto vazado, sem peso no cálculo. Amostras `importada` (vínculo com o ponto ainda não conferido na liberação) e canceladas ficam fora de tudo (migration 0019). **Confirmar com o IST (pergunta 14).**
- Regra: alerta se `valor > média + k × desvio padrão`. `k` fica em `configuracao.desvio_k`. O IST disse "20% do desvio padrão acima da média", o que daria k = 0,2 e alertaria cerca de 42% dos resultados normais. O padrão está em 1,2 (cerca de 12%) **até o IST confirmar**.
- Gravado em `alerta_desvio` com média, desvio, n e limite usados, para o alerta ser explicável.

## Correlação entre ensaios (A8)

O IST disse que, na conferência, são "verificados os ensaios que possuem algum tipo de correlação química, física ou biológica". Regras iniciais em `regra_correlacao` (valor do menor ≤ valor do maior): DBO ≤ DQO; E. coli ≤ coliformes termotolerantes ≤ totais; nitrogênio amoniacal ≤ NTK; ferro dissolvido ≤ ferro total. Violação gera aviso na conferência (não muda a conformidade). **Confirmar a lista com o IST.**

## Catálogo de pendências

| Tipo | Gerada em | Bloqueia liberação | Quem resolve |
| --- | --- | --- | --- |
| `amostra_sem_ponto` | Vínculo | Sim (resolvida pelo painel de vínculo) | Nível 1 |
| `valor_nao_reconhecido` | A2 | Sim | Nível 1 |
| `sem_resultado` | A2 | Não (a amostra não entra em conferência até ter 100% dos ensaios) | Nível 1 |
| `ensaio_desconhecido` | Vínculo | Sim | Nível 2 |
| `coordenada_divergente` | Problema 3 | Não | Nível 2 |
| `unidade_divergente` | Problema 1 | Sim | Nível 3 |
| `vmp_divergente` | Problema 2 | Sim | Nível 3 |
| `criterio_faltante` | Problema 2 | Sim | Nível 3 |
| `limite_conflitante` | SES 1468 | Não | Nível 3 |
| `amostra_ja_aprovada` | Validação | Sim | Nível 3 |

## Estrutura do pacote e testes

```text
pipeline/
  __init__.py          # __version__ = "0.1.0" (vai para lote_importacao.versao_pipeline)
  arquivo.py           # validar_xlsx(bytes) -> Workbook                             [pronto]
  layouts.py           # detectar_layout(), adaptar_amostra_resultado(), adaptar_expedicao() [pronto]
  esquema.py           # validar(df) -> (df, pendencias, recusadas, avisos)          [pronto]
  numeros.py           # números no padrão BR                                        [pronto]
  valores.py           # interpretar(valor) -> Interpretacao                          [pronto]
  classificacao.py     # categoria por código (lida do cadastro) + valores           [pronto]
  vinculo.py           # normalizar_texto_ponto(), sugerir_ponto()                   [pronto]
  importacao.py        # preparar_importacao(bytes) -> Previa (etapas 1 a 6)         [pronto]
  coordenadas.py       # extrair_coordenada(), distancia_m(), comparar_com_ponto()   [pronto]
  vmp.py               # interpretar_vmp(texto) -> VmpInterpretado                    [pronto]
  legislacao_pdf.py    # ler_relatorio_legislacao(), planejar_importacao() (UC12)    [pronto]
  unidades.py          # chave_unidade(), CatalogoUnidades                            [pronto]
  conformidade.py      # escolher_criterio(), avaliar()                               [pronto]
  parecer.py           # gerar_parecer(avaliacoes) -> (texto, conclusivo)
  historico.py         # alerta_desvio()
  correlacao.py        # checar(resultados, regras)
  modelos.py           # Pendencia, LinhaRecusada, Aviso, catálogo de pendências     [pronto]
tests/
  fixtures/planilhas.py # planilhas SINTÉTICAS geradas em memória (nunca as reais)
  test_planilhas_reais.py # só local: confere as contagens da spec com input/ (pulado no CI)
  test_valores.py      # as 16 linhas da tabela + expedição
  test_vmp.py
  test_conformidade.py # fronteiras: TC-A, TC-B, TC-C da aula; <LQ; >; Ausente; unidade
  test_parecer.py
  test_historico.py
  test_layouts.py
```

Os módulos marcados como `[pronto]` já existem com 269 testes passando (`pytest`).
