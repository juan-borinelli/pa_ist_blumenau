-- =====================================================================
-- seed.sql · Dados de referência (rodam em todos os ambientes)
-- Dados fictícios de demonstração ficam em seed_demo.sql.
-- =====================================================================

insert into public.cargo (id_cargo, codigo, nome, nivel) values
  (1, 'tecnico',     'Técnico de laboratório',          1),
  (2, 'coordenador', 'Coordenador de relatórios',       2),
  (3, 'gerente',     'Gerente técnico / Administrador', 3);

insert into public.permissao (codigo, descricao, nivel_minimo) values
  ('amostra.ver',            'UC04 Consultar amostras, resultados e alertas',      1),
  ('lote.importar',          'UC02/UC03 Importar lote e tratar pendências',         1),
  ('lote.liberar',           'UC05 Liberar lote para conferência',                  2),
  ('relatorio.conferir',     'UC06 Conferir avaliação de conformidade',             2),
  ('relatorio.exportar',     'UC07 Exportar relatório de conformidade',             2),
  ('historico.analisar',     'UC08 Analisar histórico e tendência',                 2),
  ('cadastro.cliente_ponto', 'UC09 Manter clientes e pontos de coleta',             2),
  ('cadastro.catalogo',      'UC10 Manter catálogo técnico',                        2),
  ('relatorio.aprovar',      'UC11 Aprovar resultado e emitir parecer',             3),
  ('parecer.alterar',        'UC11 Mudar parecer',                                  3),
  ('regulatorio.editar',     'UC12 Manter legislações, classes e critérios',        3),
  ('usuario.gerenciar',      'UC13 Administrar usuários e cargos',                  3),
  ('auditoria.ver',          'UC14 Consultar trilha de auditoria',                  3);

insert into public.configuracao (chave, valor, descricao) values
  ('exigir_aprovador_diferente', 'false', 'Se true, quem conferiu (UC06) não pode aprovar (UC11) o mesmo relatório'),
  ('desvio_regra',     '"media_mais_k_dp"', 'Regra do alerta de desvio (A7). A CONFIRMAR COM O IST'),
  ('desvio_k',         '1.2',  'Multiplicador do desvio padrão. A CONFIRMAR COM O IST (0.2 geraria alerta em ~42% dos resultados)'),
  ('desvio_meses',     '6',    'Janela do histórico em meses (resposta do IST)'),
  ('desvio_max_resultados', '6', 'Para pontos com coletas frequentes: usar só os últimos N resultados'),
  ('desvio_min_historico',  '3', 'Mínimo de resultados no histórico para calcular o alerta'),
  ('coordenada_tolerancia_m', '100', 'Distância a partir da qual a coordenada do ensaio 8438 diverge do ponto');

insert into public.unidade_medida (sigla, nome) values
  ('mg/L', 'miligrama por litro'), ('µg/L', 'micrograma por litro'), ('ng/L', 'nanograma por litro'),
  ('mL/L', 'mililitro por litro'), ('µS/cm', 'microsiemens por centímetro'),
  ('NTU', 'unidade nefelométrica de turbidez'), ('Pt/Co', 'unidade platina-cobalto'),
  ('UFC/100mL', 'unidades formadoras de colônia por 100 mL'), ('NMP/100mL', 'número mais provável por 100 mL'),
  ('°C', 'grau Celsius'), ('%', 'percentual'), ('FT', 'fator de toxicidade'), ('adimensional', 'sem unidade (ex.: pH)');

-- Apelidos: grafias diferentes da mesma unidade. 'µs' -> 'µS/cm' precisa de confirmação do IST.
insert into public.unidade_alias (alias, id_unidade)
select a.alias, u.id_unidade from (values
  ('mg/l', 'mg/L'), ('µg/l', 'µg/L'), ('ug/l', 'µg/L'), ('μg/l', 'µg/L'), ('ng/l', 'ng/L'),
  ('ml/l', 'mL/L'), ('µs/cm', 'µS/cm'), ('us/cm', 'µS/cm'), ('ntu', 'NTU'), ('pt/co', 'Pt/Co'),
  ('ufc/100ml', 'UFC/100mL'), ('nmp/100ml', 'NMP/100mL'), ('°c', '°C'), ('%', '%'), ('ft', 'FT'),
  ('-', 'adimensional'), ('adimensional', 'adimensional')
) as a(alias, sigla) join public.unidade_medida u on u.sigla = a.sigla;

insert into public.celula_realizacao (sigla, descricao) values
  ('AM', 'Amostragem'), ('FQ', 'Físico-química'), ('ION', 'Cromatografia iônica'),
  ('ME', 'Metais'), ('MIC', 'Microbiologia'), ('TOX', 'Toxicologia');

-- Ensaios que vêm na exportação do UltraLIMS mas não são avaliados contra legislação
insert into public.ensaio (codigo_ensaio, descricao, categoria, avalia_conformidade) values
  ('8437',  'Registro fotográfico',              'metadado_campo',     false),
  ('8438',  'Coordenadas geográficas',           'metadado_campo',     false),
  ('11455', 'descarte - R$ 25,00',               'administrativo',     false),
  ('11456', 'descarte - R$ 50,00',               'administrativo',     false),
  ('11457', 'descarte - R$ 75,00',               'administrativo',     false),
  ('11458', 'descarte - R$ 150,00',              'administrativo',     false),
  ('16307', 'Controle de qualidade SVOC',        'controle_qualidade', false);

insert into public.matriz (nome_matriz) values ('Água - BNU'), ('Efluente'), ('Alimento');
insert into public.origem_amostra (id_matriz, descricao)
select m.id_matriz, o.descricao from (values
  ('Água - BNU', 'Água Superficial'), ('Água - BNU', 'Água Subterrânea'), ('Água - BNU', 'Água Tratada'),
  ('Efluente', 'Efluente Tratado'), ('Efluente', 'Efluente Bruto')
) as o(matriz, descricao) join public.matriz m on m.nome_matriz = o.matriz;

insert into public.orgao_emissor (sigla, nome) values
  ('CONAMA', 'Conselho Nacional do Meio Ambiente'),
  ('CONSEMA', 'Conselho Estadual do Meio Ambiente de Santa Catarina'),
  ('MS', 'Ministério da Saúde'),
  ('SES/SC', 'Secretaria de Estado da Saúde de Santa Catarina');

-- A8 · Correlações físico-químicas (valor do menor <= valor do maior). Confirmar com o IST.
insert into public.regra_correlacao (analito_menor, analito_maior, descricao) values
  ('DBO', 'DQO', 'DBO não pode ser maior que DQO'),
  ('E. coli', 'Coliformes termotolerantes', 'E. coli é subconjunto dos coliformes termotolerantes'),
  ('Coliformes termotolerantes', 'Coliformes totais', 'Termotolerantes são subconjunto dos totais'),
  ('Nitrogênio amoniacal', 'Nitrogênio total Kjeldahl', 'Amoniacal é parte do NTK'),
  ('Ferro dissolvido', 'Ferro total', 'Fração dissolvida não pode superar o total');
