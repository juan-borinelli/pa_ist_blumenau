-- =====================================================================
-- seed_demo.sql · Dados FICTÍCIOS para desenvolvimento e apresentação.
-- Nunca rode em produção. Baseado no exercício da aula (CONAMA 430, Art. 16).
-- Os códigos de ensaio DEMO-* são inventados.
-- =====================================================================

insert into public.cliente (razao_social, nome_reduzido, cnpj, email) values
  ('Indústria Têxtil Exemplo Ltda', 'Têxtil Exemplo', '11222333000181', 'contato@exemplo.invalid'),
  ('Saneamento Fictício S.A.',      'Saneamento Fic', '44555666000181', 'lab@ficticio.invalid');

insert into public.ponto_coleta (id_cliente, codigo_ponto, nome_ponto, cidade, uf, latitude, longitude)
select c.id_cliente, p.codigo, p.nome, 'Blumenau', 'SC', p.lat, p.lon
from (values
  ('Têxtil Exemplo', 'ETE-01', 'Saída da ETE',          -26.900000, -49.070000),
  ('Saneamento Fic', 'PTO-01', 'Captação Rio Fictício', -26.950000, -49.100000)
) as p(cliente, codigo, nome, lat, lon)
join public.cliente c on c.nome_reduzido = p.cliente;

insert into public.ensaio (codigo_ensaio, descricao, analito, id_unidade, categoria) values
  ('DEMO-PH',  'pH',                            'pH',                      (select id_unidade from unidade_medida where sigla = 'adimensional'), 'analitico'),
  ('DEMO-TMP', 'Temperatura da amostra',        'Temperatura',             (select id_unidade from unidade_medida where sigla = '°C'), 'analitico'),
  ('DEMO-OLM', 'Óleos minerais',                'Óleos minerais',          (select id_unidade from unidade_medida where sigla = 'mg/L'), 'analitico'),
  ('DEMO-SSD', 'Materiais sedimentáveis',       'Materiais sedimentáveis', (select id_unidade from unidade_medida where sigla = 'mL/L'), 'analitico'),
  ('DEMO-ZN',  'Zinco total',                   'Zinco total',             (select id_unidade from unidade_medida where sigla = 'mg/L'), 'analitico'),
  ('DEMO-THM', 'Trihalometanos',                'Trihalometanos',          (select id_unidade from unidade_medida where sigla = 'µg/L'), 'analitico');

insert into public.legislacao (nome_legislacao, numero_legislacao, id_orgao, data_inicio_vigencia)
values ('CONAMA 430/2011 (recorte da aula)', '430/2011', (select id_orgao from orgao_emissor where sigla = 'CONAMA'), '2011-05-16');

insert into public.criterio_regulatorio
  (id_legislacao, id_ensaio, id_unidade, tipo_limite, valor_min_permitido, min_estrito, valor_max_permitido, max_estrito,
   texto_vmp, vigencia_inicio)
select l.id_legislacao, e.id_ensaio, e.id_unidade, c.tipo, c.vmin, c.min_est, c.vmax, c.max_est, c.texto, '2011-05-16'
from (values
  ('DEMO-PH',  'faixa',  5.0::numeric, false, 9.0::numeric, false, 'entre 5 e 9'),
  ('DEMO-TMP', 'maximo', null,         false, 40,           true,  'inferior a 40 °C'),
  ('DEMO-OLM', 'maximo', null,         false, 20,           false, 'até 20 mg/L'),
  ('DEMO-SSD', 'maximo', null,         false, 1,            false, 'até 1 mL/L'),
  ('DEMO-ZN',  'maximo', null,         false, 5.0,          false, 'até 5,0 mg/L')
) as c(codigo, tipo, vmin, min_est, vmax, max_est, texto)
join public.ensaio e on e.codigo_ensaio = c.codigo
cross join public.legislacao l where l.nome_legislacao = 'CONAMA 430/2011 (recorte da aula)';

-- Trihalometanos: limite em mg/L, ensaio em µg/L (problema 1 da pipeline)
insert into public.criterio_regulatorio
  (id_legislacao, id_ensaio, id_unidade, tipo_limite, valor_max_permitido, texto_vmp, vigencia_inicio)
select l.id_legislacao, e.id_ensaio, (select id_unidade from unidade_medida where sigla = 'mg/L'), 'maximo', 0.10, 'até 0,10', '2011-05-16'
from public.ensaio e, public.legislacao l
where e.codigo_ensaio = 'DEMO-THM' and l.nome_legislacao = 'CONAMA 430/2011 (recorte da aula)';

insert into public.ponto_legislacao_padrao (id_ponto_coleta, ordem, id_legislacao)
select p.id_ponto_coleta, 1, l.id_legislacao
from public.ponto_coleta p, public.legislacao l
where p.codigo_ponto = 'ETE-01' and l.nome_legislacao = 'CONAMA 430/2011 (recorte da aula)';
