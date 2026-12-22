# Decisões e perguntas em aberto

## Decisões

| Data | Decisão | Motivo |
| --- | --- | --- |
| 20/11/2026 | Entrada é o `.xlsx` exportado do UltraLIMS (layouts `amostra_resultado` e `expedicao`), não CSV | É o que o IST exporta hoje |
| 20/11/2026 | Pipeline em pacote Python separado, sem Streamlit e sem banco | Testável e reproduzível |
| 20/11/2026 | Autorização em três camadas: interface, servidor (Python) e banco (RLS + triggers) | Esconder botão não protege |
| 21/11/2026 | Escopo: sistema "mais completo" que o desafio do IST, aprovado pela professora, mas com o objetivo original: importar, tratar, avaliar e devolver | Comunicação com o IST indefinida |
| 21/11/2026 | Banco: Supabase (projeto já criado) | Auth, backup e RLS prontos |
| 21/11/2026 | Streamlit Community Cloud só para MVP e testes, com dados fictícios ou anonimizados | Apps ficam nos EUA e os termos proíbem uso comercial |
| 21/11/2026 | Portal do cliente suspenso, aguardando a professora | Fora do MVP |
| 21/11/2026 | Dicionário de dados é a fonte oficial do modelo; o conceitual antigo foi descartado | O conceitual usado no dicionário se perdeu |
| 21/11/2026 | Diagrama de casos de uso geral antigo descartado; casos de uso v2 com 14 UCs e 3 cargos com herança | Simplificar e automatizar |
| 21/11/2026 | Cargos: Gerente técnico/Administrador (3) > Coordenador de relatórios (2) > Técnico de laboratório (1) | Definido pelo autor |
| 21/11/2026 | Proposta comercial, amostragem, recebimento, atribuição e lançamento manual fora do MVP | O UltraLIMS faz; não serve ao objetivo |
| 21/11/2026 | Portaria SES 1468: códigos diferentes do mesmo analito são cadastros distintos; um critério por código, agrupados por `ensaio.analito` | Não é erro de digitação |
| 21/11/2026 | Unidade divergente: apelido para grafia; conversão só com fator aprovado pelo Gerente e só para comparar; senão `nao_avaliavel` | Respostas do IST sobre unidades e acreditação |
| 21/11/2026 | VMP em texto interpretado por um único módulo (`pipeline/vmp.py`), usado no cadastro e na verificação cruzada da importação | Um lugar só para a regra |
| 21/11/2026 | Coordenada do ensaio 8438 não é avaliada; é comparada com o ponto (tolerância 100 m) e não fica guardada em outro lugar | Minimização (LGPD) e detecção de erro de ponto |
| 21/11/2026 | "Mudar parecer" sem justificativa obrigatória, com histórico automático | Resposta do IST |
| 21/11/2026 | Alerta de desvio: média + k × desvio padrão, k = 1,2 provisório | "20% do desvio" (k = 0,2) alertaria ~42% dos resultados |
| 21/11/2026 | Segregação conferente ≠ aprovador: configurável, desligada | O Gerente herda a conferência |
| 21/11/2026 | Vínculo amostra → cliente/ponto feito manualmente num painel (UC03), em lote, com sugestões aprendidas (`ponto_alias`) e conferência do coordenador na liberação | A exportação do UltraLIMS não traz cliente nem ponto |
| 21/11/2026 | Resultado numérico (ex.: `<1`) contra limite qualitativo (`Ausente`) é `nao_avaliavel`, com motivo; o coordenador decide na conferência | Regra "nunca adivinhar": tratar `<1` como ausente seria interpretar o LQ (ver pergunta 13) |
| 21/11/2026 | Especificidade do critério: matriz e origem > só matriz > só origem > geral | A spec não previa critério só com origem; matriz é o recorte mais forte |
| 21/11/2026 | Amostra repetida no arquivo com cabeçalho diferente, e ensaio repetido na mesma amostra: as linhas são recusadas e listadas na prévia | Não há tipo de pendência para isso no banco; recusar é o caminho seguro e nada some em silêncio |
| 21/11/2026 | Data inválida, conclusão antes da coleta e ano do código diferente do ano da coleta são avisos da prévia (não gravados) | Não há tipo de pendência não bloqueante para isso; não impedem a avaliação |
| 21/11/2026 | Na expedição, resultado vazio é `sem_resultado` (o ensaio foi pedido); no layout largo, célula vazia é ensaio não pedido e é descartada | Na expedição toda linha é um ensaio pedido |
| 21/11/2026 | Testes da importação usam planilhas sintéticas geradas em memória (`tests/fixtures/planilhas.py`); as reais ficam só em `input/` e têm um teste local que confere as contagens da spec | Nenhum dado do IST no repositório |
| 21/11/2026 | Gravação do lote por uma função `gravar_lote(jsonb)` (migration 0009), `security invoker`, numa transação: ou entra tudo ou nada | Vários inserts pelo PostgREST deixariam lote pela metade em caso de erro |
| 21/11/2026 | Reimportação: amostra aprovada vira pendência `amostra_ja_aprovada` e não é regravada; amostra em conferência ou num lote aguardando liberação é recusada; amostra `importada` de lote rejeitado, cancelado ou liberado (incompleta) é regravada no lote novo | Deixa corrigir e completar amostras sem mexer no que já está em conferência |
| 21/11/2026 | Na reimportação, resultados de ensaios que não vieram no arquivo novo continuam os antigos (não há delete de resultado) | MVP; rever se o IST reimportar com ensaios removidos |
| 21/11/2026 | Catálogo inicial de ensaios gerado pelos cabeçalhos das exportações (`supabase/seed_ensaios.sql`, 318 ensaios `pendente_revisao` sem avaliar conformidade) | Sem ele, o primeiro lote real teria ~320 pendências `ensaio_desconhecido` |
| 21/11/2026 | Cada vínculo confirmado alimenta `ponto_alias` pela função `registrar_alias_ponto` (texto normalizado pela pipeline) | A spec pede `usos + 1` e o `vincular_amostras` não fazia |
| 21/11/2026 | Pendência guarda o ensaio (`pendencia_importacao.id_ensaio`); revisar o ensaio no UC10 (`revisar_ensaio`) fecha as pendências `ensaio_desconhecido` dele | Antes o ensaio só estava no texto da mensagem |
| 21/11/2026 | Coordenada divergente (problema 3) é conferida no vínculo, não na importação | Na importação a amostra ainda não tem ponto |
| 21/11/2026 | Coordenada lançada como resultado não fica no resultado: grava-se `(coordenada)`; o valor fica em `amostra.coordenada_coleta` só até o vínculo e, se divergir, na pendência (limpa em 30 dias). Exceção à regra "valor original sempre guardado" | LGPD: minimização (spec do problema 3) |
| 21/11/2026 | Legislações padrão do ponto trocadas de uma vez por `definir_legislacoes_ponto` (até 3) | Atomicidade |
| 21/11/2026 | UC13 no MVP: o Gerente convida pelo painel do Supabase; o app só define cargo e ativa/desativa. Convite pelo app (Edge Function com a chave secret) fica como evolução | A chave secret não pode entrar no app |
| 22/11/2026 | Contas criadas pelo Gerente no painel com senha provisória (Create new user + Auto Confirm); a pessoa troca em "Alterar minha senha" (confere a senha atual, conta como tentativa de login, mínimo de 10 caracteres). Convite por e-mail fica para depois do deploy | O link do convite volta à Site URL com o token depois do `#`, que o Streamlit não lê; exige modelo de e-mail com `token_hash` e endereço público |
| 22/11/2026 | Avaliação (A5) e parecer sugerido (A6) calculados em Python e gravados por `gravar_avaliacoes` (substitui tudo do relatório numa transação); a liberação avalia logo depois de `liberar_lote` e, se falhar, o relatório fica em conferência com "Reavaliar" | Uma regra só (pipeline testada); falha na avaliação não desfaz a liberação |
| 22/11/2026 | Sem data de coleta, a vigência do critério é a da data de conclusão da amostra e, sem ela, a de hoje; o motivo da avaliação diz qual foi usada | A spec pede a data da coleta; o fallback é explícito, nunca silencioso |
| 22/11/2026 | Só entram na avaliação ensaios `avalia_conformidade` (revisados no UC10); os demais aparecem como "—" na conferência | Ensaio sem unidade e analito não pode ser comparado |
| 22/11/2026 | Nenhum parâmetro com critério: parecer "inconclusivo" com texto próprio | "Tudo atende" seria falso quando nada foi avaliado |
| 22/11/2026 | Encaminhar para aprovação com item inconclusivo ou não avaliável exige marcar "revisei" | A spec diz que esses itens precisam ser vistos |
| 23/11/2026 | Histórico (A7 e UC08): estatística (média, desvio, faixa de alerta, tendência) só com amostras aprovadas; em conferência e conferidas aparecem no gráfico como ponto vazado; `importada` e cancelada ficam fora de tudo (migration 0019). Alerta já gravado não é recalculado | O vínculo de amostra `importada` ainda não teve a segunda conferência; a linha de base deve ser dado que percorreu a cadeia inteira. Pergunta 14 |
| 24/11/2026 | Produção no ar: Supabase `pa_ist_blumenau` (sa-east-1, plano gratuito) com as 19 migrations, `seed.sql` e `seed_ensaios.sql`, sem `seed_demo`; app no Community Cloud (branch `main`). Login, expiração, bloqueio após 5 senhas, logs (só UUID) e Site URL conferidos em 27/11 | Checklist de `07-producao.md` |
| 29/11/2026 | Importação de legislação pelo PDF "Ensaios da Legislação" do UltraLIMS (UC12, migration 0020). Leitura: 0 = campo vazio (mín 0 + máx X = "até X"; mín X + máx 0 = "mínimo de X"; os dois = faixa); 0 e 0 = sem limite, não vira critério; máx 0,000001 em Aus/Pres = "Ausente" só se o usuário marcar; operador ≤/≥. Linhas idênticas viram uma (`ug/L` = `µg/L`); mesmo código e classe com limites diferentes = conflito que o usuário resolve; unidade não cadastrada bloqueia a linha; ensaio fora do catálogo é criado `pendente_revisao` com nome e unidade do PDF; classe diferente de "Sem classe" é criada na legislação. Limite mudado vira nova versão (véspera); critério com vigência futura ou começando na mesma data bloqueia. Gravação numa transação | Os 6 PDFs do IST (GM/MS 888 e SES 1468) seguem o mesmo layout; no log do UltraLIMS, 0 e 0 aparece como "nao tem legislacao". Perguntas 15, 16, 19 a 21 |
| 29/11/2026 | Testes com os dados reais que o IST disponibilizou, só no projeto de produção (Supabase em São Paulo) e nunca no git | Autorização informada pela professora (pergunta 18) |
| 27/11/2026 | Repositório GitHub passa a privado; o app continua público no Community Cloud (Sharing público + reboot) | Início dos testes com dados reais; dados reais ficam no Supabase, nunca no git |
| 23/11/2026 | Início vira fila de trabalho: um cartão por tarefa que a permissão do usuário alcança (pendências do seu nível, lotes a liberar, relatórios em conferência, devolvidos, alertas de desvio sem ciência, aguardando aprovação, ensaios desconhecidos, coordenadas divergentes), cada um com link para a página. Só contagens (`count` + `head`), sem cache; alerta conta só os abertos de relatório em conferência. Sem gráficos nem estatísticas gerais | O alerta só tem sentido junto do relatório; painel gerencial não está nos casos de uso |
| 22/11/2026 | Verificação cruzada do VMP exportado (problema 2) e `criterio_faltante` ficam para depois: a gravação não guarda os VMPs da expedição e falta a legislação de cada coluna (pergunta 8) | Depende do IST |
| 22/11/2026 | Alerta de desvio (A7) gerado ao avaliar o relatório (liberação e reavaliação); alerta existente não é sobrescrito (ciência preservada). Histórico só com "=" na mesma unidade efetiva (resultado ou ensaio); desvio padrão amostral | O valor de "<LQ" é desconhecido; misturar µg/L e mg/L falsearia a média |
| 22/11/2026 | Correlação (A8) é aviso na conferência e só aponta violação certa (respeita "<" e ">"); analito da regra normalizado como no UC10 | O seed grava "DBO", o catálogo grava "dbo" |
| 22/11/2026 | UC08: tendência por regressão linear com 5 ou mais medições; aviso se a reta cruza o menor limite máximo das legislações padrão do ponto em até 90 dias; com unidades misturadas, o gráfico usa a mais frequente e avisa | Esboço alternativo (tendência preditiva) |
| 22/11/2026 | Auditoria mascara a coordenada de coleta (`amostra.coordenada_coleta` e `valor_original` da pendência `coordenada_divergente`) como `(coordenada)`; linhas antigas corrigidas na migration 0018 | A auditoria não é apagada: guardar a linha inteira desfazia a minimização da coordenada |
| 22/11/2026 | Limpeza (A10) agendada no pg_cron todo dia às 03:00 de Brasília; devolve quantas linhas limpou e grava `LIMPEZA` na auditoria. Pré-visualização de importação só existe na sessão, não há o que limpar no banco | A UC14 mostra se o job rodou |
| 22/11/2026 | UC14: até 500 linhas por consulta, com aviso para refinar; o filtro por amostra junta amostra, lote, resultados, relatórios, pendências, alertas e as exportações que citam o relatório | Consulta somente leitura e previsível |
| 21/11/2026 | Critério nasce do VMP digitado (interpretado por `pipeline/vmp.py`); `N.A`, `PA` e texto não reconhecido não viram critério; unidade escrita no VMP tem de bater com a escolhida | Um interpretador só; nada é adivinhado |
| 21/11/2026 | Mudança de limite só por "Nova versão" (`nova_versao_criterio`: encerra na véspera e cria outro); não há edição de critério pela tela | Critério já usado não muda (regra do banco) e o histórico fica legível |
| 21/11/2026 | `limite_conflitante` no UC12 é aviso com confirmação explícita, não pendência | `pendencia_importacao` exige lote; o cadastro não tem lote |
| 21/11/2026 | Conversão de unidade: o banco grava como aprovador quem está logado (trigger) | Não se forja aprovador |
| 03/12/2026 | "Esqueci minha senha" por código de 6 dígitos no e-mail (modelo Reset Password com `{{ .Token }}`), validade de 15 min, mesmo bloqueio de 5 tentativas do login; sucesso encerra o bloqueio e vai para a auditoria (migration `20261203000100`) | Link de recuperação volta com o token depois do `#`, que o Streamlit não lê; código evita isso sem página extra |
| 03/12/2026 | E-mail do Auth por SMTP próprio: conta Gmail dedicada ao projeto com senha de app (dev); remetente do domínio do IST fica como pendência de produção | O Supabase só edita modelos de e-mail com SMTP próprio, e o e-mail padrão só entrega para membros do projeto |
| 04/12/2026 | Repositório público no GitHub (autorizado pelo IST). Chaves e configuração do Supabase, inclusive a URL e a chave publishable, ficam fora do git (`.gitignore`) e só em `st.secrets`; secret scanning, push protection e Dependabot ligados; actions do CI fixadas por SHA; `main` protegida (só por PR com o CI verde, sem force-push nem exclusão) | Com o código aberto, a RLS e os gatilhos são a única fronteira real; a chave publishable é pública por definição |
| 05/12/2026 | Regras que valiam só pela prévia do Streamlit passam a valer no banco (migration `20261205000100`, auditoria de segurança de 04/12): bloqueio e nível da pendência vêm do tipo; `gravar_lote` só grava resultados e pendências das amostras do payload e gera ele mesmo `ensaio_desconhecido`; resultado só muda com a amostra `importada`; status da amostra acompanha o relatório; pendência não muda de lote/amostra/texto; relatório só nasce `em_conferencia` pelo `liberar_lote`; `registrar_evento` exige usuário ativo e a permissão da ação | Os 7 casos foram reproduzidos por teste SQL chamando a API como o próprio funcionário faria |
| 07/12/2026 | Restante da auditoria de 04/12: até 3 códigos de recuperação por e-mail por hora (migration `20261207000100`); 429/5xx do Supabase não conta como senha errada; troca de senha encerra as outras sessões; texto de dados escapado antes de virar Markdown; teto de 50.000 linhas / 2.000 colunas / 5 milhões de células na planilha; projeção de tendência além de 100 anos é ignorada; tabelas sem CSV/cópia; seleção de tabela e botões presos ao id do registro | A maior planilha real tem ~700 linhas e 327 colunas (300 colunas recusaria arquivo legítimo). CSV da tabela tirava dado sem passar pela UC07 auditada |
| 07/12/2026 | Bloqueio de 5 tentativas continua só no app: chamar o Supabase Auth direto só esbarra nos limites por IP do painel | O hook que deixaria o banco recusar a senha não existe no plano gratuito; conferir Authentication > Rate Limits no painel |
| 21/12/2026 | Bloqueio por força bruta com três contadores (senha e código por e-mail, troca por usuário) e reserva atômica da tentativa antes do Auth (migration `20261221000100`). O código de recuperação não é barrado pelo bloqueio do login, zera a cada código novo e, quando dá certo, já entra no app. `registrar_falha_login` e `login_bloqueado` removidas | Auditoria de 21/12 (achados 1, 2, 4, 5): qualquer pessoa que digitasse o e-mail 5 vezes bloqueava login, recuperação e até a troca de senha de quem estava logado. Com o app atrás de um IP só, o contador por e-mail do login continua podendo ser disparado por terceiros; o código de recuperação é a saída garantida do dono. O RPC direto exige a chave publishable, que nunca esteve no repositório |
| 22/12/2026 | `pip-audit` no CI ignora o CVE-2026-137940 (pillow 13.0.0) até sair a versão corrigida | Travamento no `ImageMath` (÷ ou % por −1 em imagem modo I vinda de TIFF). O pillow entra pelo streamlit e pelo pdfplumber; o app não usa `ImageMath` e só aceita .xlsx e PDF. Não há versão corrigida em 22/12; tirar a exceção quando houver |
| 22/12/2026 | Planilha varrida com `iterparse` antes do openpyxl (linhas, colunas, células, textos compartilhados, 50 MB por parte); PDF de legislação lido num processo separado com tetos de bytes descompactados, caracteres por página, memória e tempo | Auditoria de 21/12 (achados 3, 13 e 15): um arquivo de poucos KB fazia o openpyxl ou o pdfminer montar GB no processo do Streamlit, que é de todos. Tetos medidos nos arquivos reais (aba de 0,6 MB, 327 colunas, 2.615 textos; PDF de até 5 páginas, ~3.100 caracteres por página, ~250 KB descompactados), com margem larga |

## Perguntas em aberto para o IST

| # | Pergunta | Bloqueia? |
| --- | --- | --- |
| 1 | Existe exportação com cliente, ponto, matriz e origem por amostra? | Não: resolvido pelo painel de vínculo manual. Se existir, a sugestão vira automática |
| 2 | Como o parecer volta ao UltraLIMS/PRL? (copiar texto, importar arquivo?) | Formato do UC07 |
| 3 | Regra do desvio: k = 0,2, 1,2 ou "20% acima da média"? Mínimo de resultados? Queda também alerta? | Valor de `desvio_k` |
| 4 | Quando o LQ é maior que o limite legal (ex.: `<0,10` contra máximo 0,05), como o parecer é escrito? | Texto do status `inconclusivo` |
| 5 | Conversão de unidade cadastrada e aprovada, usada só para comparar, é aceitável? | Camada 2 do problema 1 |
| 6 | `µS` e `µS/cm` na condutividade são a mesma coisa no UltraLIMS? | Apelido de unidade |
| 7 | O que significa `PA` no VMP? | Interpretador de VMP |
| 8 | Dá para incluir legislação e classe na exportação de expedição? | Verificação cruzada de VMP |
| 9 | Por que o mesmo analito tem dois códigos na Portaria SES 1468? | Não |
| 10 | Quais correlações entre ensaios vocês conferem? | Lista em `regra_correlacao` |
| 11 | Prazo de guarda de registros de ensaio e laudo | Política de retenção |
| 12 | Amostras com ano do código diferente do ano da coleta são normais? | Não |
| 13 | Resultado `<1` (abaixo do LQ) atende um VMP `Ausente` (ex.: E. coli)? | Não: até a resposta, vira `nao_avaliavel` |
| 14 | O histórico usado no alerta de desvio e na tendência deve ter só amostras com parecer aprovado, ou também as ainda em conferência? (A aprovação valida o parecer; o valor já veio validado do UltraLIMS. Só aprovadas deixa o alerta mais lento no começo e com buracos se a aprovação atrasar) | Não: até a resposta, só aprovadas na estatística e as em conferência só no gráfico |
| 15 | No relatório "Ensaios da Legislação" do UltraLIMS, mínimo `0` quer dizer "sem mínimo"? E mínimo 0 com máximo 0 (ex.: Heptacloro na SES 1468) significa o quê? | Não: os PDFs indicam que 0 é campo vazio (Cloro residual livre mín 0,2 e máx 0) e o log do UltraLIMS trata 0 e 0 como "sem legislação"; implementado assim, falta confirmar |
| 16 | Como esse relatório mostra limite qualitativo ("Ausente"), limite só de mínimo (ex.: OD) e o operador (`<` ou `≤`)? | Importação de legislação por PDF |
| 17 | O UltraLIMS exporta a tela "Ensaios da Legislação" em Excel ou CSV? | Não: se exportar, a importação usa a planilha em vez do PDF |
| 18 | O IST autoriza usar dados reais de clientes no app de teste (Supabase em São Paulo)? | Respondida em 29/11/2026 pela professora: pode usar os dados reais que o IST disponibilizou |
| 19 | O que é a classe "ESPECIFICAÇÃO" no relatório da GM/MS 888? (No UltraLIMS a classe pode ser ligada a um cliente.) E por que "Àgua tratada" aparece como classe? | Não: até a resposta, entram como classes da legislação |
| 20 | Máximo 0,000001 em Aus/Pres quer dizer "Ausente"? E Aus/Pres com 0 e 0 (SUB - Coliformes, SUB - E. coli)? | Não: "Ausente" só com confirmação na importação; 0 e 0 fica sem critério |
| 21 | Por que o mesmo código aparece com limite e também com 0 e 0 (Paraquate, Picloram, Ferro), ou em ppb e µg/L (Microcistinas)? | Não: a importação pede para escolher a linha válida |
| 22 | Quais matrizes e origens o IST usa no UltraLIMS (lista completa, com os nomes exatos)? Quem deve poder cadastrar novas no motor? | Não: o Gerente cadastra no Catálogo (UC10) quando o PDF trouxer uma que falta |

## Plano de construção

Cada etapa termina com testes verdes. A ordem prioriza o que destrava as outras.

1. **Fundação:** repositório, `pyproject.toml`, `ruff`, `pytest`, `.gitignore`, `.streamlit/config.toml`, CI com `pytest`, `ruff`, `pip-audit` e `gitleaks`.
2. **Banco:** `supabase db push` das migrations, `seed.sql`, `seed_demo.sql`, primeiro Gerente.
3. **Pipeline núcleo:** `valores.py`, `conformidade.py`, `vmp.py`, `unidades.py` com todos os testes da especificação.
4. **Esqueleto do app:** login (UC01), sessão, `exigir_permissao`, `st.navigation` por permissão, logout, bloqueio por força bruta.
5. **Importação:** layouts, esquema, classificação, prévia e gravação (UC02), pendências (UC03).
6. **Cadastros:** UC09, UC10, UC12 (com interpretador de VMP), UC13.
7. **Conferência:** liberar lote (UC05), avaliação, parecer sugerido, conferência (UC06).
8. **Aprovação e saída:** UC11, exportação (UC07), consulta (UC04).
9. **Histórico:** alerta de desvio (A7), correlação (A8), UC08.
10. **Operação:** auditoria (UC14), limpeza (A10), checklist de produção do documento de arquitetura.
