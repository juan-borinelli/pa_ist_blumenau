# Casos de uso v2

Versão de 21/11/2026. Substitui o diagrama geral antigo ("Diagrama Neon") e os fluxos UC01–UC19 da pasta `por atividade`. Base: o esboço `alternativo/UCs.pdf`, com o que era necessário dos UC01–UC19.

![Diagrama de casos de uso v2](img/casos-de-uso.png)

## Cargos e hierarquia

| Nível | Cargo | Papel no processo |
| --- | --- | --- |
| 3 | Gerente técnico / Administrador | Decisões de maior importância: parecer técnico, aprovação final e emissão, limites legais, usuários e auditoria. Equivale ao Responsável Técnico do diagrama antigo. |
| 2 | Coordenador de relatórios | Aprova pontualmente as ações do técnico (libera lotes) e faz as tarefas de média importância: conferência, exportação, cadastros, histórico. Equivale ao Analista de Ensaios antigo. |
| 1 | Técnico de laboratório | Operacional: importa resultados, trata pendências, consulta. |

**Regra de herança:** um cargo executa todos os casos de uso do seu nível e dos níveis abaixo. Nunca o contrário. No banco isso é `cargo.nivel` e `permissao.nivel_minimo` (ver `03-modelo-de-dados.md`).

**Segregação de funções (configurável, desligada no MVP):** como o Gerente herda tudo, ele pode conferir (UC06) e aprovar (UC11) a mesma amostra. Se o IST quiser quem conferiu diferente de quem aprova, basta ligar a regra em `configuracao.exigir_aprovador_diferente`.

## Casos de uso

### Nível 1 — Técnico de laboratório

**UC01 Autenticar-se** (todos os cargos)
- Login por e-mail e senha (Supabase Auth). Bloqueio por 15 min após 5 falhas. Expira após 30 min sem uso ou 10 h de sessão.
- Não há cadastro público: contas só por convite (UC13).
- Esqueci minha senha: na tela de login, a pessoa informa o e-mail e recebe um código de 6 dígitos (vale 15 min). A mensagem é a mesma exista a conta ou não. Código errado tem contador próprio, separado do login (5 erros em 15 min; pedir um código novo zera): senha errada digitada por outra pessoa não impede o dono de recuperar a conta. Com o código certo, grava a nova senha (mínimo 10), registra `SENHA_REDEFINIDA` na auditoria, encerra o bloqueio e já entra no app.
- Permissão: nenhuma (pré-condição de todos os outros).

**UC02 Importar lote de resultados**
- O técnico envia o arquivo exportado do UltraLIMS (`.xlsx`; layouts "amostra × resultado" e "expedição").
- O sistema executa A1 (valida arquivo e esquema), A2 (normaliza valores) e A3 (classifica ensaios não analíticos e coordenadas) e mostra uma pré-visualização: amostras, resultados, contagens e pendências.
- O técnico confirma ou cancela. Confirmar grava o lote com status `aguardando_liberacao`. Nada é descartado em silêncio.
- Arquivo duplicado (mesmo hash SHA-256) gera aviso, não bloqueio.
- Permissão: `lote.importar`.

**UC03 Tratar pendências da importação**
- **Painel de vínculo** (a exportação do UltraLIMS não traz cliente nem ponto): o técnico escolhe cliente e ponto para cada amostra, ou seleciona várias e aplica o mesmo ponto de uma vez. O ponto traz junto a origem/matriz padrão e as legislações padrão.
- O sistema sugere o ponto quando já viu aquele texto antes (descrição do ponto na expedição, prefixo do código externo), mas a sugestão só vale depois que o técnico confirma. Cada vínculo registra quem fez, quando e se foi manual ou sugestão confirmada.
- O ponto só pode ser trocado antes da liberação do lote. Na liberação (UC05), o coordenador vê o resumo amostra → cliente → ponto e é a segunda conferência do vínculo.
- Outras pendências que o técnico resolve: confirmar valor não reconhecido, marcar resultado ausente (`________`) como "sem resultado".
- Pendências que sobem para nível 2 ou 3: ensaio desconhecido (UC10), unidade divergente sem conversão cadastrada (UC12), coordenada divergente do ponto (UC09).
- Lote só pode ser liberado (UC05) sem pendências bloqueantes.
- Permissão: `lote.importar`.

**UC04 Consultar amostras, resultados e alertas**
- Busca por amostra, ponto, cliente, período e status. Mostra resultados com destaque em vermelho e negrito quando não atendem, os alertas de desvio e o parecer, se já existe.
- Permissão: `amostra.ver`.

### Nível 2 — Coordenador de relatórios

**UC05 Liberar lote para conferência**
- Aprovação pontual do trabalho do técnico: revisa o resumo do lote e libera.
- Ao liberar, o sistema cria um relatório por amostra (status `em_conferencia`) e executa A4 a A8: aplica as legislações padrão do ponto, avalia a conformidade, gera o parecer sugerido, detecta desvios e checa correlações.
- Só amostras com 100% dos ensaios concluídos entram em conferência, conforme o IST.
- Pode rejeitar o lote com motivo (volta ao técnico).
- Permissão: `lote.liberar`.

**UC06 Conferir avaliação de conformidade**
- Tela equivalente à "Conferência de relatório" do UltraLIMS: resultado, unidade, VMP de cada legislação, status por legislação, alertas.
- O coordenador pode trocar ou incluir legislações e classes (até 3). O sistema reavalia na hora.
- Itens `inconclusivo` e `nao_avaliavel` precisam ser vistos. `sem_criterio` é informativo (a legislação não regula aquele ensaio), exceto quando o VMP exportado do UltraLIMS mostra um limite que não está cadastrado: aí vira pendência bloqueante `criterio_faltante`, resolvida no UC12.
- Alerta de desvio: registrar ciência e, se quiser, uma observação.
- Encaminha para aprovação (status `conferido`).
- Permissão: `relatorio.conferir`.

**UC07 Exportar relatório de conformidade**
- Seleciona amostras com parecer aprovado e baixa um `.xlsx` com resultados, VMPs, status por legislação e texto do parecer, para levar ao UltraLIMS/PRL.
- Exportação sanitizada contra injeção de fórmula e registrada na auditoria.
- Permissão: `relatorio.exportar`.

**UC08 Analisar histórico e tendência**
- Escolhe ponto e ensaio: tabela e gráfico dos últimos 6 meses (ou últimos 6 resultados), com os limites legais e a faixa de alerta desenhados.
- Faixa de alerta e tendência usam só amostras aprovadas; as em conferência aparecem no gráfico como ponto vazado. Amostras ainda não liberadas ficam de fora.
- Evolução: tendência preditiva do esboço alternativo (regressão com 5 ou mais medições, aviso se o limite for cruzado em menos de 90 dias).
- Permissão: `historico.analisar`.

**UC09 Manter clientes e pontos de coleta**
- CRUD de clientes e pontos, incluindo as legislações padrão do ponto (usadas em A4) e as coordenadas.
- Resolve pendências de coordenada divergente.
- Desativar em vez de apagar quando houver amostra ligada.
- Permissão: `cadastro.cliente_ponto`.

**UC10 Manter catálogo técnico**
- Ensaios (código UltraLIMS, descrição, analito, categoria, avalia conformidade), unidades e seus apelidos (`ug/L` = `µg/L`), matrizes, origens, células de realização.
- Resolve pendências de ensaio desconhecido criadas na importação.
- Permissão: `cadastro.catalogo`.

### Nível 3 — Gerente técnico / Administrador

**UC11 Emitir parecer técnico e aprovar resultado**
- Revê a conferência, aceita ou altera o texto do parecer e aprova. Status `aprovado`, com data e autor.
- "Mudar parecer": não exige justificativa (resposta do IST), mas toda alteração fica no histórico do relatório: "usuário A alterou de X para Y", com data.
- Pode devolver ao coordenador com observação.
- Permissões: `relatorio.aprovar`, `parecer.alterar`.

**UC12 Manter legislações, classes e critérios**
- Legislações, órgão emissor, classes e critérios (tipo de limite, operadores ≤ ou <, valor qualitativo, unidade, matriz, origem, alarme, textos de parecer favorável e desfavorável).
- O VMP pode ser digitado como texto ("até 15,00", "de 6,00 a 9,00"): o sistema interpreta e mostra o resultado da interpretação antes de salvar.
- Mudança de limite cria nova versão por vigência; nunca edita um critério já usado.
- Cadastra conversões de unidade permitidas para comparação (ex.: µg/L → mg/L), se o IST aprovar (ver `04-pipeline.md`, problema 1).
- Avisa quando o mesmo analito tem limites diferentes na mesma legislação, classe e matriz.
- Importa a legislação do PDF "Ensaios da Legislação" do UltraLIMS (uma legislação + matriz + origem por arquivo): prévia linha a linha (novo, igual, nova versão, conflito, sem limite, bloqueado) e gravação atômica. Ensaios fora do catálogo entram pendentes de revisão (UC10).
- Permissão: `regulatorio.editar`.

**UC13 Administrar usuários e cargos**
- Convida usuário, define cargo, desativa (não apaga), redefine MFA.
- Permissão: `usuario.gerenciar`.

**UC14 Consultar trilha de auditoria**
- Filtros por usuário, entidade, amostra e período. Somente leitura.
- Permissão: `auditoria.ver`.

## Automações (o sistema faz, sem ator)

| Código | Automação | Disparo | Substitui |
| --- | --- | --- | --- |
| A1 | Validar arquivo (tamanho, ZIP, macro) e esquema (colunas, códigos, datas) | UC02 | Parte do UC13 antigo (validação) |
| A2 | Normalizar valores nos 16 formatos do UltraLIMS | UC02 | Digitação e conversão manual |
| A3 | Classificar ensaios não analíticos (descarte, registro fotográfico, QC) e extrair coordenadas | UC02 | — |
| A4 | Aplicar legislações e classes padrão do ponto | UC05 | Seleção manual repetitiva |
| A5 | Avaliar conformidade de cada resultado em cada legislação | UC05, UC06 | UC14 antigo (comparação manual) |
| A6 | Gerar texto do parecer no padrão do IST | UC05, UC06 | Redação manual |
| A7 | Detectar desvio histórico | UC05 | UC19 antigo |
| A8 | Checar correlação entre ensaios (ex.: DBO ≤ DQO) | UC05 | Verificação manual citada pelo IST |
| A9 | Registrar auditoria | Toda gravação | — |
| A10 | Limpar pré-visualizações e pendências resolvidas | Diário | — |

## O que aconteceu com cada caso de uso antigo

| Antigo | Destino | Motivo |
| --- | --- | --- |
| UC01 Manter clientes | UC09 | Mantido, junto com pontos |
| UC02 Manter pontos de coleta | UC09 | Mantido, com legislações padrão |
| UC03 Manter ensaios, unidades, matrizes | UC10 | Mantido |
| UC04 Manter profissionais e células | UC13 (usuários) e UC10 (células) | Profissional vira usuário com cargo |
| UC05 Manter legislações, classes, critérios | UC12 | Mantido e ampliado |
| UC06 Elaborar proposta comercial | Removido | Fora do objetivo (pipeline de conformidade); feito no UltraLIMS |
| UC07 Registrar amostragem | Removido | A amostra chega pela importação |
| UC08 Aprovar/encerrar proposta | Removido | Fora do objetivo |
| UC09 Registrar recebimento | Removido | Feito no UltraLIMS |
| UC10 Conferir/liberar amostra (integridade física) | Removido | Feito no UltraLIMS |
| UC11 Atribuir ensaio a profissional/célula | Removido | Feito no UltraLIMS; a célula chega na importação |
| UC12 Lançar resultado | UC02 (importação) | Lançamento manual fica como evolução |
| UC13 Validar resultado | A1/A2 + UC05 | Validação técnica automática; o coordenador libera |
| UC14 Avaliar conformidade e gerar parecer | A5/A6 + UC06 + UC11 | Comparação automática; humanos conferem e aprovam |
| UC15 Elaborar relatório | UC07 | O relatório oficial continua no UltraLIMS/PRL |
| UC16 Aprovar e emitir relatório | UC11 | Mantido |
| UC17 Consultar amostras, resultados, relatórios | UC04 | Só interno; portal do cliente suspenso |
| UC18 Avaliar histórico | UC08 | Mantido |
| UC19 Gerar alerta de desvio | A7 + UC06 | Automático; o coordenador dá ciência |
| Alt. UC05 Analisar tendência preditiva | UC08 (evolução) | Depende de histórico suficiente |
| Alt. "Sinalizar parâmetros não conformes" | A5 (destaque em vermelho) | Automático |

## Evolução (fora do MVP)

- Lançar resultado manualmente (o IST citou "resultados digitados manualmente").
- Tendência preditiva (UC08).
- Limites compostos ("até 120 mg/L ou remoção de 60%").
- Alerta no momento em que o técnico conclui o ensaio, o que exige integração com o UltraLIMS.
- Portal do cliente: aguardando decisão da professora.
