-- =====================================================================
-- Teste de fluxo e permissões. Rodar num banco local com
-- 00_stub_supabase.sql + migrations + seed + seed_demo.
-- Cada bloco "deve falhar" captura o erro e registra PASSOU/FALHOU.
-- =====================================================================
\set ON_ERROR_STOP 1
set client_min_messages = warning;

create temp table resultado_teste (n serial, teste text, ok boolean, detalhe text);
grant all on resultado_teste to authenticated, anon;
grant usage on sequence resultado_teste_n_seq to authenticated, anon;

-- usuários
insert into auth.users values
  ('00000000-0000-0000-0000-000000000001', 'tecnico@ist.invalid'),
  ('00000000-0000-0000-0000-000000000002', 'coord@ist.invalid'),
  ('00000000-0000-0000-0000-000000000003', 'gerente@ist.invalid'),
  ('00000000-0000-0000-0000-000000000004', 'inativo@ist.invalid');
insert into public.usuario (id_usuario, nome, id_cargo, ativo) values
  ('00000000-0000-0000-0000-000000000001', 'Técnico Teste', 1, true),
  ('00000000-0000-0000-0000-000000000002', 'Coordenador Teste', 2, true),
  ('00000000-0000-0000-0000-000000000003', 'Gerente Teste', 3, true),
  ('00000000-0000-0000-0000-000000000004', 'Ex-funcionário', 3, false);

create or replace function pg_temp.como(p_uid text) returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claim.sub', p_uid, false);
end $$;

-- macro: executa SQL que DEVE falhar
create or replace function pg_temp.deve_falhar(p_teste text, p_sql text) returns void language plpgsql as $$
begin
  begin
    execute p_sql;
    insert into resultado_teste (teste, ok, detalhe) values (p_teste, false, 'executou sem erro');
  exception when others then
    insert into resultado_teste (teste, ok, detalhe) values (p_teste, true, sqlerrm);
  end;
end $$;
create or replace function pg_temp.verifica(p_teste text, p_cond boolean, p_det text default null) returns void language plpgsql as $$
begin
  insert into resultado_teste (teste, ok, detalhe) values (p_teste, coalesce(p_cond, false), p_det);
end $$;
grant execute on all functions in schema pg_temp to authenticated, anon;

-- ---------------- anon ----------------
set role anon;
select pg_temp.deve_falhar('anon não lê clientes', 'select * from public.cliente');
select pg_temp.deve_falhar('anon não executa liberar_lote', 'select public.liberar_lote(1)');
select pg_temp.verifica('anon reserva tentativa de login', public.reservar_tentativa('senha', 'x@y.z') is not null);
reset role;

-- ---------------- força bruta (auditoria 21/12/2026, achados 1, 2, 4 e 5) ----------------
create or replace function pg_temp.reserva(p_tipo text, p_email text) returns boolean language sql as $$
  select public.reservar_tentativa(p_tipo, p_email) is not null $$;
grant execute on all functions in schema pg_temp to authenticated, anon;
set role anon;
select pg_temp.verifica('5 reservas de senha e a 6ª é recusada (e-mail sem diferenciar maiúsculas)',
  (select array_agg(pg_temp.reserva('senha', e) order by n)
   from (values (1, 'Alvo@IST.invalid'), (2, 'alvo@ist.invalid'), (3, ' alvo@ist.invalid'), (4, 'ALVO@ist.invalid'),
                (5, 'alvo@ist.invalid'), (6, 'alvo@ist.invalid')) v(n, e))
  = array[true, true, true, true, true, false]);
select pg_temp.verifica('bloqueio por senha não barra o código de recuperação', pg_temp.reserva('codigo', 'alvo@ist.invalid'));
select pg_temp.deve_falhar('anon não grava falha de login direto (função removida)', $q$select public.registrar_falha_login('alvo@ist.invalid')$q$);
select pg_temp.deve_falhar('anon não consulta bloqueio direto (função removida)', $q$select public.login_bloqueado('alvo@ist.invalid')$q$);
select pg_temp.deve_falhar('anon não chama a contagem interna', $q$select public.tentativa_bloqueada('x', 'senha')$q$);
select pg_temp.deve_falhar('tipo de tentativa desconhecido', $q$select public.reservar_tentativa('outro', 'alvo@ist.invalid')$q$);
select pg_temp.deve_falhar('anon não reserva troca de senha', $q$select public.reservar_tentativa('troca', null)$q$);
select pg_temp.deve_falhar('anon não registra senha redefinida', 'select public.registrar_senha_redefinida()');
select pg_temp.deve_falhar('anon não conclui troca de senha', 'select public.concluir_troca_senha()');
select pg_temp.deve_falhar('anon não lê as tentativas', 'select * from public.tentativa_login');
select pg_temp.verifica('até 3 pedidos de código por e-mail por hora (maiúsculas não contornam)',
  (select array_agg(public.pode_enviar_codigo(e) order by n)
   from (values (1, 'Vitima@IST.invalid'), (2, 'vitima@ist.invalid'), (3, ' vitima@ist.invalid'), (4, 'VITIMA@ist.invalid')) v(n, e))
  = array[true, true, true, false]);
select pg_temp.verifica('limite de código é por e-mail', public.pode_enviar_codigo('outra@ist.invalid'));
select pg_temp.deve_falhar('anon não lê os pedidos de código', 'select * from public.envio_codigo');
reset role;

-- liberar devolve a reserva (429/5xx), mas só falha recente
set role anon;
select public.liberar_tentativa(public.reservar_tentativa('senha', 'liberar@ist.invalid')) from generate_series(1, 6);
select pg_temp.verifica('reserva liberada (429/5xx) não conta como falha', pg_temp.reserva('senha', 'liberar@ist.invalid'));
reset role;
update public.tentativa_login set quando = now() - interval '5 minutes'
where email_hash = public.hash_email('liberar@ist.invalid');
do $$ declare v bigint := (select id_tentativa from public.tentativa_login where email_hash = public.hash_email('liberar@ist.invalid'));
begin
  set local role anon;
  perform public.liberar_tentativa(v);
end $$;
select pg_temp.verifica('liberar não apaga falha com mais de 2 minutos',
  (select count(*) from public.tentativa_login where email_hash = public.hash_email('liberar@ist.invalid')) = 1);

-- ---------------- esqueci minha senha ----------------
set role anon;
select public.reservar_tentativa('senha', 'tecnico@ist.invalid') from generate_series(1, 5);
select public.reservar_tentativa('codigo', 'tecnico@ist.invalid') from generate_series(1, 5);
select pg_temp.verifica('código: 5 erros e a 6ª é recusada', not pg_temp.reserva('codigo', 'tecnico@ist.invalid'));
reset role;
-- pedir código novo zera o contador do código (o envio fica num comando à parte: now() muda)
select public.pode_enviar_codigo('tecnico@ist.invalid');
set role anon;
select pg_temp.verifica('código novo zera o contador do código', pg_temp.reserva('codigo', 'tecnico@ist.invalid'));
select pg_temp.verifica('código novo não zera o contador da senha', not pg_temp.reserva('senha', 'tecnico@ist.invalid'));
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select public.registrar_senha_redefinida();
select public.registrar_evento('SENHA_ALTERADA', 'usuario');
select pg_temp.deve_falhar('app não forja SENHA_REDEFINIDA pelo registrar_evento',
  $q$select public.registrar_evento('SENHA_REDEFINIDA', 'usuario')$q$);
reset role;
select pg_temp.como('');
set role anon;
select pg_temp.verifica('senha redefinida pelo código encerra o bloqueio da senha', pg_temp.reserva('senha', 'tecnico@ist.invalid'));
reset role;
select pg_temp.verifica('auditoria registra SENHA_REDEFINIDA e SENHA_ALTERADA',
  exists (select 1 from public.auditoria where acao = 'SENHA_REDEFINIDA' and id_usuario = '00000000-0000-0000-0000-000000000001')
  and exists (select 1 from public.auditoria where acao = 'SENHA_ALTERADA' and id_usuario = '00000000-0000-0000-0000-000000000001'));

-- ---------------- troca de senha logado (achado 5) ----------------
set role anon;
select public.reservar_tentativa('senha', 'coord@ist.invalid') from generate_series(1, 5);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.verifica('bloqueio por e-mail não barra a troca de senha logado', pg_temp.reserva('troca', 'coord@ist.invalid'));
select public.reservar_tentativa('troca', null) from generate_series(1, 4);
select pg_temp.verifica('troca: 5 senhas atuais erradas e a 6ª é recusada', not pg_temp.reserva('troca', null));
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
select pg_temp.verifica('contador da troca é por usuário', pg_temp.reserva('troca', 'coord@ist.invalid'));
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select public.concluir_troca_senha();
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.verifica('troca concluída zera o contador da troca', pg_temp.reserva('troca', null));
reset role;
select pg_temp.como('');

-- ---------------- inativo ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000004');
set role authenticated;
select pg_temp.verifica('usuário inativo não lê nada', (select count(*) from public.cliente) = 0);
reset role;

-- ---------------- técnico importa ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select pg_temp.verifica('técnico tem 2 permissões', (select count(*) from public.minhas_permissoes()) = 2);
select pg_temp.verifica('técnico lê clientes', (select count(*) from public.cliente) = 2);
select pg_temp.deve_falhar('técnico não cadastra legislação',
  $q$insert into public.legislacao (nome_legislacao) values ('Lei pirata')$q$);
select pg_temp.deve_falhar('técnico não lê auditoria (erro ou zero linhas)',
  $q$do $d$ begin if (select count(*) from public.auditoria) = 0 then raise exception 'zero linhas'; end if; end $d$$q$);
select pg_temp.deve_falhar('técnico não cria lote em nome de outro',
  $q$insert into public.lote_importacao (id_usuario, nome_arquivo, hash_sha256, layout, versao_pipeline)
     values ('00000000-0000-0000-0000-000000000002', 'x.xlsx', repeat('a', 64), 'expedicao', '0.1.0')$q$);

insert into public.lote_importacao (nome_arquivo, hash_sha256, layout, versao_pipeline)
values ('demo.xlsx', repeat('b', 64), 'amostra_resultado', '0.1.0');

insert into public.amostra (codigo_interno, codigo_externo, id_ponto_coleta, data_hora_coleta, id_lote)
values ('900001/2026', '1.BNU.2026', (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'),
        '2026-11-10 10:00-03', (select max(id_lote) from public.lote_importacao));

insert into public.resultado_ensaio (id_amostra, id_ensaio, id_lote, resultado_original, operador_resultado, valor_numerico, id_unidade, status_resultado)
select a.id_amostra, e.id_ensaio, a.id_lote, v.orig, v.op, v.val, e.id_unidade, 'valido'
from public.amostra a, (values
  ('DEMO-PH', '7.2', '=', 7.2), ('DEMO-TMP', '40', '=', 40), ('DEMO-OLM', '<0,50', '<', 0.50),
  ('DEMO-SSD', '1', '=', 1), ('DEMO-ZN', '6,1', '=', 6.1), ('DEMO-THM', '<8,00', '<', 8.00)
) as v(cod, orig, op, val)
join public.ensaio e on e.codigo_ensaio = v.cod
where a.codigo_interno = '900001/2026';

select pg_temp.deve_falhar('técnico não libera lote',
  $q$update public.lote_importacao set status_lote = 'liberado'$q$);
select pg_temp.deve_falhar('técnico não executa liberar_lote',
  $q$select public.liberar_lote((select max(id_lote) from public.lote_importacao))$q$);
insert into public.pendencia_importacao (id_lote, tipo, bloqueante, nivel_resolucao, mensagem)
values ((select max(id_lote) from public.lote_importacao), 'unidade_divergente', true, 3, 'Trihalometanos: µg/L x mg/L');
select pg_temp.deve_falhar('técnico não resolve pendência de nível 3',
  $q$select public.resolver_pendencia((select max(id_pendencia) from public.pendencia_importacao), 'ok')$q$);
reset role;

-- ---------------- coordenador ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.deve_falhar('lote com pendência bloqueante não é liberado',
  $q$select public.liberar_lote((select max(id_lote) from public.lote_importacao))$q$);
reset role;

select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
select public.resolver_pendencia((select max(id_pendencia) from public.pendencia_importacao), 'Conversão µg/L -> mg/L cadastrada');
insert into public.conversao_unidade (id_unidade_origem, id_unidade_destino, fator, aprovado_por)
values ((select id_unidade from public.unidade_medida where sigla = 'µg/L'), (select id_unidade from public.unidade_medida where sigla = 'mg/L'),
        0.001, '00000000-0000-0000-0000-000000000003');
reset role;

select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
create temp table rel as select * from public.liberar_lote((select max(id_lote) from public.lote_importacao));
select pg_temp.verifica('liberar_lote cria 1 relatório', (select count(*) from rel) = 1);
select pg_temp.verifica('legislação padrão do ponto aplicada',
  (select count(*) from public.relatorio_legislacao where id_relatorio = (select id_relatorio from rel)) = 1);
select pg_temp.verifica('amostra em conferência',
  (select status_amostra from public.amostra where codigo_interno = '900001/2026') = 'em_conferencia');

-- avaliação gravada pela pipeline (aqui simulada)
insert into public.avaliacao_conformidade (id_relatorio, id_resultado, id_legislacao, id_criterio, status, limite_aplicado, versao_pipeline)
select (select id_relatorio from rel), r.id_resultado, c.id_legislacao, c.id_criterio,
       case e.codigo_ensaio when 'DEMO-TMP' then 'nao_atende' when 'DEMO-ZN' then 'nao_atende' else 'atende' end,
       to_jsonb(c), '0.1.0'
from public.resultado_ensaio r
join public.ensaio e on e.id_ensaio = r.id_ensaio
join public.criterio_regulatorio c on c.id_ensaio = r.id_ensaio;
select pg_temp.verifica('6 avaliações gravadas', (select count(*) from public.avaliacao_conformidade) = 6);

update public.relatorio set parecer_sugerido = 'Os resultados atendem às especificações aplicadas neste documento, exceto para os parâmetros Temperatura e Zinco total (CONAMA 430/2011).',
                            parecer_conclusivo = 'desfavoravel'
where id_relatorio = (select id_relatorio from rel);
select pg_temp.deve_falhar('coordenador não altera parecer final',
  $q$update public.relatorio set parecer_final = 'Atende' where id_relatorio = (select id_relatorio from rel)$q$);
select pg_temp.deve_falhar('coordenador não aprova direto da conferência',
  $q$update public.relatorio set status_relatorio = 'aprovado' where id_relatorio = (select id_relatorio from rel)$q$);
update public.relatorio set status_relatorio = 'conferido' where id_relatorio = (select id_relatorio from rel);
select pg_temp.verifica('conferido_por preenchido pelo banco',
  (select conferido_por from public.relatorio where id_relatorio = (select id_relatorio from rel)) = '00000000-0000-0000-0000-000000000002');
select pg_temp.deve_falhar('coordenador não aprova relatório conferido',
  $q$update public.relatorio set status_relatorio = 'aprovado' where id_relatorio = (select id_relatorio from rel)$q$);
select pg_temp.deve_falhar('avaliação não muda depois de conferido',
  $q$update public.avaliacao_conformidade set status = 'atende'$q$);
reset role;

-- ---------------- gerente ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
select pg_temp.deve_falhar('não se forja aprovador',
  $q$do $d$ begin
       update public.relatorio set aprovado_por = '00000000-0000-0000-0000-000000000001' where id_relatorio = (select id_relatorio from rel);
       if (select aprovado_por from public.relatorio where id_relatorio = (select id_relatorio from rel)) is null then
         raise exception 'campo ignorado, como esperado'; end if; end $d$$q$);
update public.relatorio set parecer_final = 'Os resultados atendem às especificações aplicadas neste documento, exceto para os parâmetros Temperatura e Zinco total (CONAMA 430/2011). Recomenda-se nova coleta.'
where id_relatorio = (select id_relatorio from rel);
update public.relatorio set status_relatorio = 'aprovado' where id_relatorio = (select id_relatorio from rel);
select pg_temp.verifica('aprovado_por = gerente',
  (select aprovado_por from public.relatorio where id_relatorio = (select id_relatorio from rel)) = '00000000-0000-0000-0000-000000000003');
select pg_temp.verifica('amostra aprovada',
  (select status_amostra from public.amostra where codigo_interno = '900001/2026') = 'aprovada');
select pg_temp.verifica('histórico registra mudança de parecer e status',
  (select count(*) from public.relatorio_historico where id_relatorio = (select id_relatorio from rel)
     and campo in ('parecer_final', 'status_relatorio')) >= 3);
select pg_temp.deve_falhar('relatório aprovado é imutável',
  $q$update public.relatorio set parecer_final = 'outro' where id_relatorio = (select id_relatorio from rel)$q$);
select pg_temp.deve_falhar('resultado de amostra aprovada é imutável',
  $q$update public.resultado_ensaio set valor_numerico = 5 where id_ensaio = (select id_ensaio from public.ensaio where codigo_ensaio = 'DEMO-ZN')$q$);
select pg_temp.deve_falhar('critério já usado não muda o limite',
  $q$update public.criterio_regulatorio set valor_max_permitido = 7 where id_ensaio = (select id_ensaio from public.ensaio where codigo_ensaio = 'DEMO-ZN')$q$);
update public.criterio_regulatorio set vigencia_fim = '2026-12-31' where id_ensaio = (select id_ensaio from public.ensaio where codigo_ensaio = 'DEMO-ZN');
select pg_temp.verifica('critério usado aceita encerrar vigência', true);
select pg_temp.deve_falhar('vigências sobrepostas são recusadas',
  $q$insert into public.criterio_regulatorio (id_legislacao, id_ensaio, id_unidade, tipo_limite, valor_max_permitido, texto_vmp, vigencia_inicio)
     select id_legislacao, id_ensaio, id_unidade, 'maximo', 4, 'até 4', '2026-06-01' from public.criterio_regulatorio
     where id_ensaio = (select id_ensaio from public.ensaio where codigo_ensaio = 'DEMO-ZN')$q$);
select pg_temp.deve_falhar('gerente não muda o próprio cargo',
  $q$update public.usuario set id_cargo = 1 where id_usuario = '00000000-0000-0000-0000-000000000003'$q$);
select pg_temp.deve_falhar('ninguém apaga auditoria', $q$delete from public.auditoria$q$);
select pg_temp.verifica('gerente lê auditoria', (select count(*) from public.auditoria) > 0);
reset role;

-- ---------------- vínculo manual (0008) ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
update public.ponto_coleta set id_origem_padrao = (select id_origem from public.origem_amostra where descricao = 'Efluente Tratado')
where codigo_ponto = 'ETE-01';
reset role;

select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
insert into public.lote_importacao (nome_arquivo, hash_sha256, layout, versao_pipeline)
values ('demo2.xlsx', repeat('c', 64), 'amostra_resultado', '0.1.0');
insert into public.amostra (codigo_interno, data_hora_coleta, id_lote)
select v.cod, '2026-11-15 09:00-03', (select max(id_lote) from public.lote_importacao)
from (values ('900002/2026'), ('900003/2026')) as v(cod);
insert into public.resultado_ensaio (id_amostra, id_ensaio, id_lote, resultado_original, operador_resultado, valor_numerico, id_unidade, status_resultado)
select a.id_amostra, e.id_ensaio, a.id_lote, '7', '=', 7, e.id_unidade, 'valido'
from public.amostra a, public.ensaio e where a.codigo_interno in ('900002/2026', '900003/2026') and e.codigo_ensaio = 'DEMO-PH';
select pg_temp.verifica('vincular_amostras vincula 2 de uma vez',
  public.vincular_amostras(array(select id_amostra from public.amostra where codigo_interno in ('900002/2026', '900003/2026')),
                           (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01')) = 2);
select pg_temp.verifica('vínculo registra quem vinculou e preenche a origem padrão do ponto',
  (select bool_and(vinculado_por = '00000000-0000-0000-0000-000000000001' and vinculo_tipo = 'manual' and id_origem is not null)
   from public.amostra where codigo_interno in ('900002/2026', '900003/2026')));
insert into public.ponto_alias (texto_normalizado, id_ponto_coleta)
values ('saída da ete', (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'));
select pg_temp.deve_falhar('técnico não forja quem vinculou',
  $q$do $d$ begin
       update public.amostra set vinculado_por = '00000000-0000-0000-0000-000000000003' where codigo_interno = '900002/2026';
       if (select vinculado_por from public.amostra where codigo_interno = '900002/2026') = '00000000-0000-0000-0000-000000000001' then
         raise exception 'campo ignorado, como esperado'; end if; end $d$$q$);
reset role;

select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.verifica('lote vinculado é liberado com 2 relatórios',
  (select count(*) from public.liberar_lote((select max(id_lote) from public.lote_importacao))) = 2);
reset role;

select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select pg_temp.deve_falhar('ponto não muda depois da liberação',
  $q$update public.amostra set id_ponto_coleta = (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'PTO-01')
     where codigo_interno = '900002/2026'$q$);
reset role;

-- ---------------- gravar_lote (UC02, migration 0009) ----------------
create temp table lote_json (nome text primary key, j jsonb);
grant all on lote_json to authenticated;
insert into lote_json values ('novo', $j${
  "nome_arquivo": "expedicao.xlsx", "hash_sha256": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
  "layout": "expedicao", "versao_pipeline": "0.1.0",
  "ensaios_novos": [{"codigo_ensaio": "77701", "descricao": "Ensaio novo de teste"}],
  "amostras": [{"codigo_interno": "70001", "codigo_externo": "70001.BNU.2026", "descricao_ponto": "Ponto X",
                "data_coleta": "2026-03-05T00:00:00-03:00", "data_conclusao": null}],
  "resultados": [
    {"codigo_amostra": "70001", "codigo_ensaio": "DEMO-PH", "resultado_original": "7.2", "operador": "=",
     "valor_numerico": "7.2", "valor_texto": null, "id_unidade": null, "lq": null,
     "data_inicio_ensaio": null, "data_conclusao_ensaio": null, "status": "valido"},
    {"codigo_amostra": "70001", "codigo_ensaio": "77701", "resultado_original": "4,6.1", "operador": null,
     "valor_numerico": null, "valor_texto": null, "id_unidade": null, "lq": null,
     "data_inicio_ensaio": null, "data_conclusao_ensaio": null, "status": "nao_reconhecido"}],
  "pendencias": [
    {"tipo": "amostra_sem_ponto", "bloqueante": true, "nivel_resolucao": 1, "mensagem": "sem ponto",
     "codigo_amostra": "70001", "codigo_ensaio": null, "valor_original": null},
    {"tipo": "ensaio_desconhecido", "bloqueante": true, "nivel_resolucao": 2, "mensagem": "77701 desconhecido",
     "codigo_amostra": null, "codigo_ensaio": "77701", "valor_original": null},
    {"tipo": "valor_nao_reconhecido", "bloqueante": true, "nivel_resolucao": 1, "mensagem": "valor",
     "codigo_amostra": "70001", "codigo_ensaio": "77701", "valor_original": "4,6.1"}]
}$j$);
insert into lote_json select 'quebrado', jsonb_set(j, '{resultados,0,status}', '"invalido"') from lote_json where nome = 'novo';
insert into lote_json select 'reimporta', jsonb_set(jsonb_set(j, '{resultados,0,valor_numerico}', '"7.5"'),
  '{hash_sha256}', to_jsonb(repeat('f', 64))) from lote_json where nome = 'novo';
insert into lote_json select 'coordenada', jsonb_set(jsonb_set(jsonb_set(j, '{amostras,0,codigo_interno}', '"70009"'),
  '{amostras,0,coordenada_coleta}', '"-26.900000,-49.070000"'), '{hash_sha256}', to_jsonb(repeat('9', 64)))
  #- '{resultados}' || '{"resultados": [], "pendencias": [], "ensaios_novos": []}'
  from lote_json where nome = 'novo';
insert into lote_json select 'aprovada', jsonb_set(j, '{amostras,0,codigo_interno}', '"900001/2026"')
  from lote_json where nome = 'novo';

select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select pg_temp.deve_falhar('gravar_lote é atômico: erro no meio não deixa lote',
  $q$select public.gravar_lote((select j from lote_json where nome = 'quebrado'))$q$);
select pg_temp.verifica('nada gravado do lote quebrado',
  not exists (select 1 from public.amostra where codigo_interno = '70001')
  and not exists (select 1 from public.ensaio where codigo_ensaio = '77701'));
select pg_temp.verifica('técnico grava lote com gravar_lote',
  public.gravar_lote((select j from lote_json where nome = 'novo')) > 0);
select pg_temp.verifica('lote com contagens e dono',
  (select (qtd_amostras, qtd_resultados, id_usuario) = (1, 2, '00000000-0000-0000-0000-000000000001'::uuid)
   from public.lote_importacao where hash_sha256 = repeat('e', 64)));
select pg_temp.verifica('ensaio desconhecido criado como pendente_revisao sem avaliar',
  (select (situacao_cadastro, avalia_conformidade) = ('pendente_revisao', false)
   from public.ensaio where codigo_ensaio = '77701'));
select pg_temp.verifica('3 pendências ligadas a amostra e resultado',
  (select count(*) = 3 and count(id_amostra) = 2 and count(id_resultado) = 1
   from public.pendencia_importacao p join public.lote_importacao l using (id_lote)
   where l.hash_sha256 = repeat('e', 64)));
select pg_temp.deve_falhar('não reimporta amostra de lote aguardando liberação',
  $q$select public.gravar_lote((select j from lote_json where nome = 'reimporta'))$q$);
update public.lote_importacao set status_lote = 'cancelado' where hash_sha256 = repeat('e', 64);
select pg_temp.verifica('reimporta depois de cancelar o lote anterior',
  public.gravar_lote((select j from lote_json where nome = 'reimporta')) > 0);
select pg_temp.verifica('reimportação atualiza resultado e lote da amostra',
  (select r.valor_numerico = 7.5 and a.id_lote = r.id_lote and a.id_lote = (select id_lote from public.lote_importacao
     where hash_sha256 = repeat('f', 64))
   from public.resultado_ensaio r join public.amostra a using (id_amostra) join public.ensaio e using (id_ensaio)
   where a.codigo_interno = '70001' and e.codigo_ensaio = 'DEMO-PH'));
select pg_temp.verifica('gravar_lote com coordenada da coleta',
  public.gravar_lote((select j from lote_json where nome = 'coordenada')) > 0);
select pg_temp.verifica('coordenada fica na amostra (temporária, até o vínculo)',
  (select coordenada_coleta from public.amostra where codigo_interno = '70009') = '-26.900000,-49.070000');
select pg_temp.deve_falhar('amostra aprovada não é regravada',
  $q$select public.gravar_lote((select j from lote_json where nome = 'aprovada'))$q$);
select public.registrar_alias_ponto(array['ponto x', 'ponto x', ''],
  (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'));
select public.registrar_alias_ponto(array['ponto x'], (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'));
select pg_temp.verifica('ponto_alias aprende com o vínculo (usos + 1)',
  (select usos from public.ponto_alias where texto_normalizado = 'ponto x') = 2);
reset role;

select pg_temp.como('00000000-0000-0000-0000-000000000004');
set role authenticated;
select pg_temp.deve_falhar('usuário inativo não grava lote',
  $q$select public.gravar_lote((select j from lote_json where nome = 'novo'))$q$);
reset role;

-- ---------------- revisar_ensaio (UC10, migration 0010) ----------------
select pg_temp.verifica('pendência ensaio_desconhecido guarda o ensaio',
  (select count(*) from public.pendencia_importacao p join public.ensaio e using (id_ensaio)
   where p.tipo = 'ensaio_desconhecido' and e.codigo_ensaio = '77701') >= 1);
select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select pg_temp.deve_falhar('técnico não revisa ensaio',
  $q$select public.revisar_ensaio((select id_ensaio from public.ensaio where codigo_ensaio = '77701'),
     '{"categoria": "analitico", "avalia_conformidade": true, "situacao_cadastro": "ativo"}')$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.verifica('revisão como pendente não fecha pendência',
  public.revisar_ensaio((select id_ensaio from public.ensaio where codigo_ensaio = '77701'),
    '{"analito": "teste", "categoria": "analitico", "avalia_conformidade": false, "situacao_cadastro": "pendente_revisao"}') = 0);
select pg_temp.verifica('coordenador revisa ensaio e fecha as pendências dele',
  public.revisar_ensaio((select id_ensaio from public.ensaio where codigo_ensaio = '77701'),
    $j${"descricao": "Ensaio revisado", "analito": "teste", "categoria": "analitico", "avalia_conformidade": true,
        "id_unidade": null, "situacao_cadastro": "ativo"}$j$) >= 1);
select pg_temp.verifica('revisão fecha só ensaio_desconhecido; valor não reconhecido continua aberto',
  not exists (select 1 from public.pendencia_importacao p join public.ensaio e using (id_ensaio)
                  where e.codigo_ensaio = '77701' and p.tipo = 'ensaio_desconhecido' and not p.resolvida)
  and exists (select 1 from public.pendencia_importacao p join public.ensaio e using (id_ensaio)
              where e.codigo_ensaio = '77701' and p.tipo = 'valor_nao_reconhecido' and not p.resolvida));
select pg_temp.verifica('cadastro do ensaio atualizado',
  (select (descricao, analito, avalia_conformidade, situacao_cadastro) = ('Ensaio revisado', 'teste', true, 'ativo')
   from public.ensaio where codigo_ensaio = '77701'));
select pg_temp.deve_falhar('não avalia conformidade de ensaio não analítico',
  $q$select public.revisar_ensaio((select id_ensaio from public.ensaio where codigo_ensaio = '8437'),
     '{"categoria": "metadado_campo", "avalia_conformidade": true, "situacao_cadastro": "ativo"}')$q$);
reset role;

-- ---------------- definir_legislacoes_ponto (UC09, migration 0011) ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select pg_temp.deve_falhar('técnico não troca legislações do ponto',
  $q$select public.definir_legislacoes_ponto((select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'PTO-01'), '[]')$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.verifica('coordenador define legislação padrão do ponto',
  public.definir_legislacoes_ponto((select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'PTO-01'),
    jsonb_build_array(jsonb_build_object('id_legislacao',
      (select id_legislacao from public.legislacao where nome_legislacao = 'CONAMA 430/2011 (recorte da aula)')))) = 1);
select pg_temp.deve_falhar('mesma legislação duas vezes no ponto é recusada e nada muda',
  $q$select public.definir_legislacoes_ponto((select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'PTO-01'),
     jsonb_build_array(jsonb_build_object('id_legislacao', 1), jsonb_build_object('id_legislacao', 1)))$q$);
select pg_temp.verifica('legislação anterior preservada depois da recusa',
  (select count(*) from public.ponto_legislacao_padrao p join public.ponto_coleta c using (id_ponto_coleta)
   where c.codigo_ponto = 'PTO-01') = 1);
select pg_temp.deve_falhar('no máximo 3 legislações por ponto',
  $q$select public.definir_legislacoes_ponto(1, '[{"id_legislacao":1},{"id_legislacao":2},{"id_legislacao":3},{"id_legislacao":4}]')$q$);
select pg_temp.verifica('lista vazia limpa as legislações do ponto',
  public.definir_legislacoes_ponto((select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'PTO-01'), '[]') = 0);
reset role;

-- ---------------- nova_versao_criterio e conversão (UC12, migration 0013) ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.deve_falhar('coordenador não cria versão de critério',
  $q$select public.nova_versao_criterio(1, '{"vigencia_inicio": "2030-01-01"}')$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
create temp table v_crit as
  select c.id_criterio from public.criterio_regulatorio c join public.ensaio e using (id_ensaio)
  where e.codigo_ensaio = 'DEMO-OLM' and c.ativo and c.vigencia_fim is null;
select pg_temp.deve_falhar('nova versão não pode começar antes da atual',
  $q$select public.nova_versao_criterio((select id_criterio from v_crit), '{"vigencia_inicio": "2000-01-01",
     "id_unidade": 1, "tipo_limite": "maximo", "valor_max_permitido": "4", "texto_vmp": "até 4"}')$q$);
select pg_temp.verifica('gerente cria nova versão do critério',
  public.nova_versao_criterio((select id_criterio from v_crit),
    jsonb_build_object('vigencia_inicio', '2030-01-01', 'id_unidade',
      (select id_unidade from public.criterio_regulatorio where id_criterio = (select id_criterio from v_crit)),
      'tipo_limite', 'maximo', 'valor_max_permitido', '4.0', 'texto_vmp', 'até 4,0 mg/L')) > 0);
select pg_temp.verifica('versão anterior termina na véspera e a nova herda a combinação',
  (select vigencia_fim = '2029-12-31' from public.criterio_regulatorio where id_criterio = (select id_criterio from v_crit))
  and (select count(*) from public.criterio_regulatorio c join public.ensaio e using (id_ensaio)
       where e.codigo_ensaio = 'DEMO-OLM' and c.vigencia_inicio = '2030-01-01' and c.valor_max_permitido = 4.0) = 1);
insert into public.conversao_unidade (id_unidade_origem, id_unidade_destino, fator, aprovado_por)
select (select id_unidade from public.unidade_medida where sigla = 'ng/L'), (select id_unidade from public.unidade_medida where sigla = 'mg/L'),
       0.000001, '00000000-0000-0000-0000-000000000001';
select pg_temp.verifica('conversão é aprovada por quem está logado (não se forja aprovador)',
  (select aprovado_por from public.conversao_unidade c join public.unidade_medida u on u.id_unidade = c.id_unidade_origem
   where u.sigla = 'ng/L') = '00000000-0000-0000-0000-000000000003');
reset role;

-- ---------------- importar_legislacao_pdf (UC12, migration 0020) ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.deve_falhar('coordenador não importa legislação do PDF',
  $q$select public.importar_legislacao_pdf('{"legislacao": {"nome_legislacao": "X"}, "criterios": []}')$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
create temp table v_pdf as
select public.importar_legislacao_pdf(jsonb_build_object(
  'legislacao', jsonb_build_object('nome_legislacao', 'Portaria PDF 1/2026', 'data_inicio_vigencia', '2026-01-01'),
  'classes', jsonb_build_array('ESPECIFICAÇÃO'),
  'ensaios', jsonb_build_array(jsonb_build_object('codigo_ensaio', 'PDF-1', 'descricao', 'Ensaio do PDF',
    'id_unidade', (select id_unidade from public.unidade_medida where sigla = 'mg/L'))),
  'criterios', jsonb_build_array(
    jsonb_build_object('codigo_ensaio', 'PDF-1', 'classe', null, 'id_unidade',
      (select id_unidade from public.unidade_medida where sigla = 'mg/L'), 'tipo_limite', 'maximo',
      'valor_max_permitido', '15', 'texto_vmp', 'até 15', 'vigencia_inicio', '2026-01-01'),
    jsonb_build_object('codigo_ensaio', 'PDF-1', 'classe', 'ESPECIFICAÇÃO', 'id_unidade',
      (select id_unidade from public.unidade_medida where sigla = 'mg/L'), 'tipo_limite', 'minimo',
      'valor_min_permitido', '0.2', 'texto_vmp', 'mínimo de 0,2', 'vigencia_inicio', '2026-01-01'))
)) as r;
select pg_temp.verifica('gerente importa legislação nova do PDF com classe e ensaio novos',
  (select r->>'criterios' = '2' and r->>'ensaios_criados' = '1' and r->>'classes_criadas' = '1' from v_pdf),
  (select r::text from v_pdf));
select pg_temp.verifica('ensaio do PDF entra pendente de revisão, sem avaliar conformidade, com a unidade',
  (select situacao_cadastro = 'pendente_revisao' and not avalia_conformidade and id_unidade is not null
   from public.ensaio where codigo_ensaio = 'PDF-1'));
select pg_temp.verifica('critério com classe ligado à classe criada',
  (select count(*) from public.criterio_regulatorio c join public.classe_legislacao cl using (id_classe)
   where cl.nome_classe = 'ESPECIFICAÇÃO' and c.id_legislacao = (select (r->>'id_legislacao')::int from v_pdf)
     and c.tipo_limite = 'minimo' and c.valor_min_permitido = 0.2) = 1);
create temp table v_pdf2 as
select public.importar_legislacao_pdf(jsonb_build_object(
  'legislacao', jsonb_build_object('id_legislacao', (select (r->>'id_legislacao')::int from v_pdf)),
  'criterios', jsonb_build_array(jsonb_build_object('codigo_ensaio', 'PDF-1', 'classe', null,
    'id_unidade', (select id_unidade from public.unidade_medida where sigla = 'mg/L'), 'tipo_limite', 'maximo',
    'valor_max_permitido', '10', 'texto_vmp', 'até 10', 'vigencia_inicio', '2027-01-01',
    'id_criterio_anterior', (select c.id_criterio from public.criterio_regulatorio c join public.ensaio e using (id_ensaio)
      where e.codigo_ensaio = 'PDF-1' and c.id_classe is null))))) as r;
select pg_temp.verifica('reimportar com limite novo cria versão e encerra a anterior na véspera',
  (select r->>'versoes' = '1' from v_pdf2)
  and (select vigencia_fim = '2026-12-31' from public.criterio_regulatorio c join public.ensaio e using (id_ensaio)
       where e.codigo_ensaio = 'PDF-1' and c.id_classe is null and c.valor_max_permitido = 15));
select pg_temp.deve_falhar('não cria legislação com nome repetido',
  $q$select public.importar_legislacao_pdf('{"legislacao": {"nome_legislacao": "Portaria PDF 1/2026"},
     "criterios": []}')$q$);
select pg_temp.deve_falhar('classe que não existe na legislação é recusada',
  $q$select public.importar_legislacao_pdf(jsonb_build_object(
     'legislacao', jsonb_build_object('nome_legislacao', 'Portaria PDF 2/2026'),
     'criterios', jsonb_build_array(jsonb_build_object('codigo_ensaio', 'PDF-1', 'classe', 'Inexistente',
       'id_unidade', 1, 'tipo_limite', 'maximo', 'valor_max_permitido', '1', 'texto_vmp', 'até 1',
       'vigencia_inicio', '2026-01-01'))))$q$);
select pg_temp.verifica('importação recusada não deixa legislação pela metade',
  not exists (select 1 from public.legislacao where nome_legislacao = 'Portaria PDF 2/2026'));
reset role;

-- ---------------- contas (UC13, migration 0014) ----------------
insert into auth.users (id, email) values ('00000000-0000-0000-0000-000000000009', 'convidado@ist.invalid');
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.deve_falhar('coordenador não lista contas do Auth',
  $q$select * from public.contas_sem_cadastro()$q$);
select pg_temp.deve_falhar('coordenador não lê e-mails dos usuários',
  $q$select * from public.emails_dos_usuarios()$q$);
select pg_temp.deve_falhar('coordenador não cadastra usuário',
  $q$insert into public.usuario (id_usuario, nome, id_cargo) values ('00000000-0000-0000-0000-000000000009', 'Novo', 1)$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
select pg_temp.verifica('gerente vê só a conta convidada sem cadastro',
  (select array_agg(email) from public.contas_sem_cadastro()) = array['convidado@ist.invalid']);
insert into public.usuario (id_usuario, nome, id_cargo) values ('00000000-0000-0000-0000-000000000009', 'Novo Técnico', 1);
select pg_temp.verifica('depois do cadastro a conta sai da lista e o e-mail aparece para o gerente',
  not exists (select 1 from public.contas_sem_cadastro())
  and (select email from public.emails_dos_usuarios() where id_usuario = '00000000-0000-0000-0000-000000000009')
      = 'convidado@ist.invalid');
update public.usuario set id_cargo = 2, ativo = false where id_usuario = '00000000-0000-0000-0000-000000000009';
select pg_temp.verifica('gerente muda cargo e desativa outro usuário',
  (select (id_cargo, ativo) = (2::smallint, false) from public.usuario
   where id_usuario = '00000000-0000-0000-0000-000000000009'));
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000009');
set role authenticated;
select pg_temp.verifica('usuário desativado fica sem permissões',
  (select count(*) from public.minhas_permissoes()) = 0);
reset role;

-- ---------------- gravar_avaliacoes e trocar_legislacoes_relatorio (etapa 7, migration 0015) ----------------
create temp table v_rel as
  select r.id_relatorio, a.id_amostra,
         (select id_resultado from public.resultado_ensaio x where x.id_amostra = a.id_amostra limit 1) as id_resultado,
         (select id_legislacao from public.legislacao where nome_legislacao = 'CONAMA 430/2011 (recorte da aula)') as id_leg
  from public.relatorio r join public.amostra a using (id_amostra) where a.codigo_interno = '900003/2026';
grant select on v_rel to authenticated;
select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select pg_temp.deve_falhar('técnico não grava avaliação',
  $q$select public.gravar_avaliacoes((select id_relatorio from v_rel), '[]', 'x', 'favoravel')$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.verifica('trocar para a mesma lista não muda nada',
  public.trocar_legislacoes_relatorio((select id_relatorio from v_rel),
    (select coalesce(jsonb_agg(jsonb_build_object('id_legislacao', id_legislacao, 'id_classe', id_classe) order by ordem), '[]')
     from public.relatorio_legislacao where id_relatorio = (select id_relatorio from v_rel))) = false);
select pg_temp.verifica('coordenador troca as legislações do relatório',
  public.trocar_legislacoes_relatorio((select id_relatorio from v_rel), '[]') = true);
select pg_temp.verifica('coordenador grava avaliações e parecer de uma vez',
  public.gravar_avaliacoes((select id_relatorio from v_rel),
    jsonb_build_array(jsonb_build_object('id_resultado', (select id_resultado from v_rel), 'id_legislacao',
      (select id_leg from v_rel), 'status', 'sem_criterio', 'versao_pipeline', '0.1.0')),
    'Texto sugerido', 'inconclusivo') = 1);
select pg_temp.verifica('regravar substitui (não duplica) e atualiza o parecer',
  public.gravar_avaliacoes((select id_relatorio from v_rel),
    jsonb_build_array(jsonb_build_object('id_resultado', (select id_resultado from v_rel), 'id_legislacao',
      (select id_leg from v_rel), 'status', 'sem_criterio', 'versao_pipeline', '0.1.0')),
    'Outro texto', 'inconclusivo') = 1);
select pg_temp.verifica('uma avaliação e o parecer novo',
  (select count(*) from public.avaliacao_conformidade where id_relatorio = (select id_relatorio from v_rel)) = 1
  and (select parecer_sugerido from public.relatorio where id_relatorio = (select id_relatorio from v_rel)) = 'Outro texto');
select pg_temp.deve_falhar('não grava avaliação com resultado de outra amostra',
  $q$select public.gravar_avaliacoes((select id_relatorio from v_rel),
     jsonb_build_array(jsonb_build_object('id_resultado',
       (select min(id_resultado) from public.resultado_ensaio where id_amostra <> (select id_amostra from v_rel)),
       'id_legislacao', (select id_leg from v_rel), 'status', 'sem_criterio', 'versao_pipeline', '0.1.0')), 'x', 'inconclusivo')$q$);
select pg_temp.deve_falhar('critério obrigatório fora de sem_criterio (atômico)',
  $q$select public.gravar_avaliacoes((select id_relatorio from v_rel),
     jsonb_build_array(jsonb_build_object('id_resultado', (select id_resultado from v_rel), 'id_legislacao',
       (select id_leg from v_rel), 'status', 'atende', 'versao_pipeline', '0.1.0')), 'x', 'favoravel')$q$);
select pg_temp.verifica('falha não apagou as avaliações anteriores',
  (select count(*) from public.avaliacao_conformidade where id_relatorio = (select id_relatorio from v_rel)) = 1);
reset role;

-- ---------------- devolução com observação (UC11, migration 0016) ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select public.trocar_legislacoes_relatorio((select id_relatorio from v_rel),
  jsonb_build_array(jsonb_build_object('id_legislacao', (select id_leg from v_rel))));
update public.relatorio set status_relatorio = 'conferido' where id_relatorio = (select id_relatorio from v_rel);
select pg_temp.deve_falhar('coordenador não devolve relatório (é do gerente)',
  $q$update public.relatorio set status_relatorio = 'em_conferencia', observacao_devolucao = 'x'
     where id_relatorio = (select id_relatorio from v_rel)$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
update public.relatorio set status_relatorio = 'em_conferencia', observacao_devolucao = 'Revisar a legislação do ponto'
 where id_relatorio = (select id_relatorio from v_rel);
select pg_temp.verifica('gerente devolve com observação e o histórico registra',
  (select status_relatorio from public.relatorio where id_relatorio = (select id_relatorio from v_rel)) = 'em_conferencia'
  and exists (select 1 from public.relatorio_historico where id_relatorio = (select id_relatorio from v_rel)
              and campo = 'observacao_devolucao' and valor_novo = 'Revisar a legislação do ponto'
              and id_usuario = '00000000-0000-0000-0000-000000000003'));
select pg_temp.verifica('amostra volta para em conferência',
  (select status_amostra from public.amostra where id_amostra = (select id_amostra from v_rel)) = 'em_conferencia');
reset role;

-- ---------------- historico_ponto_analito (A7/UC08, migration 0017) ----------------
update public.ensaio set analito = 'ph teste' where codigo_ensaio = 'DEMO-PH';
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.verifica('histórico traz a unidade do ensaio quando o resultado não tem',
  (select bool_and(id_unidade = (select id_unidade from public.ensaio where codigo_ensaio = 'DEMO-PH'))
          and count(*) >= 1 and bool_and(codigo_amostra is not null)
   from public.historico_ponto_analito(
     (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'), 'ph teste', now() + interval '1 day', 120)));
select pg_temp.verifica('histórico (0019) só traz amostra liberada e marca a aprovada',
  (select bool_and(a.status_amostra in ('em_conferencia', 'conferida', 'aprovada')
                   and h.aprovada = (a.status_amostra = 'aprovada'))
   from public.historico_ponto_analito(
     (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'), 'ph teste', now() + interval '1 day', 120) h
   join public.resultado_ensaio r using (id_resultado)
   join public.amostra a on a.id_amostra = r.id_amostra));
select pg_temp.verifica('histórico respeita a data de corte (só antes)',
  not exists (select 1 from public.historico_ponto_analito(
     (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'), 'ph teste', '2000-01-01', 1200)));
reset role;
set role anon;
select pg_temp.deve_falhar('anon não lê histórico',
  $q$select * from public.historico_ponto_analito(1, 'x', now())$q$);
reset role;

-- ---------------- auditoria sem coordenada e limpeza (A10, migration 0018) ----------------
select pg_temp.como('00000000-0000-0000-0000-000000000003');
create temp table v_coord as
  select id_amostra, id_lote from public.amostra where status_amostra = 'importada'
  order by id_amostra limit 1;
update public.amostra set coordenada_coleta = '-26.91, -49.07' where id_amostra = (select id_amostra from v_coord);
update public.amostra set coordenada_coleta = null where id_amostra = (select id_amostra from v_coord);
insert into public.pendencia_importacao (id_lote, id_amostra, tipo, bloqueante, nivel_resolucao, mensagem, valor_original)
select id_lote, id_amostra, 'coordenada_divergente', false, 2, 'teste', '-26.91, -49.07' from v_coord;
update public.pendencia_importacao set resolvida = true, resolucao = 'conferido em campo'
 where tipo = 'coordenada_divergente' and valor_original = '-26.91, -49.07';
select pg_temp.verifica('auditoria mascara a coordenada da amostra e da pendência',
  exists (select 1 from public.auditoria where entidade = 'amostra' and antes ->> 'coordenada_coleta' = '(coordenada)')
  and exists (select 1 from public.auditoria where entidade = 'pendencia_importacao'
              and depois ->> 'valor_original' = '(coordenada)')
  and not exists (select 1 from public.auditoria where (antes::text || coalesce(depois::text, '')) like '%-26.91%'));
select pg_temp.verifica('pendência comum mantém o valor original na auditoria',
  public.mascarar_auditoria('pendencia_importacao', '{"tipo": "valor_nao_reconhecido", "valor_original": "abc"}')
    ->> 'valor_original' = 'abc');
select pg_temp.verifica('limpeza devolve o resumo',
  (select public.limpar_dados_temporarios()) ?& array['pendencias', 'coordenadas', 'tentativas_login']);
select pg_temp.verifica('limpeza registra LIMPEZA na auditoria',
  exists (select 1 from public.auditoria where acao = 'LIMPEZA' and entidade = 'sistema'));
set role authenticated;
select pg_temp.deve_falhar('gerente não executa a limpeza pelo app', 'select public.limpar_dados_temporarios()');
reset role;

-- ---------------- API direta (auditoria de segurança de 04/12/2026, migration 0022) ----------------
-- Com o repositório público, o banco é a fronteira: estes casos chamam PostgREST/RPC como
-- um usuário com a chave publishable faria, sem passar pela prévia do Streamlit.
-- Estado aqui: 900001/2026 aprovada; 900002/2026 e 900003/2026 em conferência; 77701 ativo.
create or replace function pg_temp.lote(p_hash text, p_amostras jsonb, p_resultados jsonb,
                                        p_pendencias jsonb default '[]', p_ensaios jsonb default '[]')
returns jsonb language sql as $$
  select jsonb_build_object('nome_arquivo', 'api.xlsx', 'hash_sha256', repeat(p_hash, 64), 'layout', 'expedicao',
    'versao_pipeline', '0.1.0', 'ensaios_novos', p_ensaios, 'amostras', p_amostras,
    'resultados', p_resultados, 'pendencias', p_pendencias)
$$;
grant execute on all functions in schema pg_temp to authenticated, anon;

select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
-- 1. pendência: tipo decide bloqueio e nível; ensaio novo sempre gera ensaio_desconhecido
select public.gravar_lote(pg_temp.lote('1',
  '[{"codigo_interno": "70010", "data_coleta": "2026-03-05T00:00:00-03:00"}]',
  '[{"codigo_amostra": "70010", "codigo_ensaio": "77702", "resultado_original": "1", "operador": "=",
     "valor_numerico": "1", "status": "valido"}]',
  '[{"tipo": "ensaio_desconhecido", "bloqueante": false, "nivel_resolucao": 1, "mensagem": "m",
     "codigo_ensaio": "77702"}]',
  '[{"codigo_ensaio": "77702", "descricao": "x"}]'));
select pg_temp.verifica('pendência rebaixada pelo cliente volta a nível 2 e bloqueante',
  (select bool_and(p.nivel_resolucao = 2 and p.bloqueante) and count(*) = 1
   from public.pendencia_importacao p join public.ensaio e using (id_ensaio)
   where e.codigo_ensaio = '77702' and p.tipo = 'ensaio_desconhecido'));
select pg_temp.deve_falhar('técnico não resolve ensaio_desconhecido rebaixado no payload',
  $q$select public.resolver_pendencia((select max(p.id_pendencia) from public.pendencia_importacao p
     join public.ensaio e using (id_ensaio) where e.codigo_ensaio = '77702'), 'ok')$q$);
select public.gravar_lote(pg_temp.lote('2',
  '[{"codigo_interno": "70011", "data_coleta": "2026-03-05T00:00:00-03:00"}]',
  '[{"codigo_amostra": "70011", "codigo_ensaio": "77703", "resultado_original": "1", "operador": "=",
     "valor_numerico": "1", "status": "valido"}]',
  '[]', '[{"codigo_ensaio": "77703", "descricao": "Ensaio omitido"}]'));
select pg_temp.verifica('ensaio novo sem pendência no payload ganha ensaio_desconhecido do banco',
  exists (select 1 from public.pendencia_importacao p join public.ensaio e using (id_ensaio)
          join public.lote_importacao l using (id_lote)
          where e.codigo_ensaio = '77703' and p.tipo = 'ensaio_desconhecido' and p.bloqueante
            and p.nivel_resolucao = 2 and l.hash_sha256 = repeat('2', 64)
            and p.mensagem = 'Ensaio 77703 (Ensaio omitido) não está cadastrado'));
insert into public.pendencia_importacao (id_lote, id_amostra, tipo, bloqueante, nivel_resolucao, mensagem)
select id_lote, id_amostra, 'unidade_divergente', false, 1, 'rebaixada no insert'
from public.amostra where codigo_interno = '70010';
select pg_temp.verifica('insert direto de pendência também segue o catálogo',
  (select (bloqueante, nivel_resolucao) = (true, 3::smallint) from public.pendencia_importacao
   where mensagem = 'rebaixada no insert'));

-- 2. gravar_lote só grava resultados e pendências das amostras que passaram pela guarda
select pg_temp.deve_falhar('gravar_lote não inclui resultado em amostra aprovada fora de amostras[]',
  $q$select public.gravar_lote(pg_temp.lote('3', '[]',
     '[{"codigo_amostra": "900001/2026", "codigo_ensaio": "77701", "resultado_original": "1", "operador": "=",
        "valor_numerico": "1", "status": "valido"}]'))$q$);
select pg_temp.deve_falhar('gravar_lote não altera resultado de amostra em conferência',
  $q$select public.gravar_lote(pg_temp.lote('4', '[]',
     '[{"codigo_amostra": "900002/2026", "codigo_ensaio": "DEMO-PH", "resultado_original": "99", "operador": "=",
        "valor_numerico": "99", "status": "valido"}]'))$q$);
select pg_temp.deve_falhar('gravar_lote não cria pendência em amostra de outro lote em conferência',
  $q$select public.gravar_lote(pg_temp.lote('5', '[]', '[]',
     '[{"tipo": "valor_nao_reconhecido", "bloqueante": true, "nivel_resolucao": 1, "mensagem": "trava",
        "codigo_amostra": "900002/2026"}]'))$q$);
select pg_temp.verifica('resultado da amostra em conferência intacto',
  (select valor_numerico from public.resultado_ensaio r join public.amostra a using (id_amostra)
   join public.ensaio e using (id_ensaio) where a.codigo_interno = '900002/2026' and e.codigo_ensaio = 'DEMO-PH') = 7);

-- 3. resultado de amostra aprovada não recebe ensaio novo
select pg_temp.deve_falhar('técnico não inclui resultado em amostra aprovada',
  $q$insert into public.resultado_ensaio (id_amostra, id_ensaio, id_lote, resultado_original, operador_resultado,
       valor_numerico, status_resultado)
     select a.id_amostra, e.id_ensaio, a.id_lote, '999', '=', 999, 'valido'
     from public.amostra a cross join public.ensaio e where a.codigo_interno = '900001/2026' and e.codigo_ensaio = 'PDF-1'$q$);

-- 4. depois da liberação, status, ponto e resultados só mudam pelo fluxo
select pg_temp.deve_falhar('técnico não altera resultado de amostra em conferência',
  $q$update public.resultado_ensaio set valor_numerico = 999
     where id_amostra = (select id_amostra from public.amostra where codigo_interno = '900002/2026')$q$);
select pg_temp.deve_falhar('técnico não volta amostra liberada para importada',
  $q$update public.amostra set status_amostra = 'importada' where codigo_interno = '900002/2026'$q$);
select pg_temp.deve_falhar('técnico não troca ponto de amostra liberada (nem voltando o status antes)',
  $q$do $d$ begin
       update public.amostra set status_amostra = 'importada' where codigo_interno = '900002/2026';
       update public.amostra set id_ponto_coleta = (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'PTO-01')
        where codigo_interno = '900002/2026';
       update public.amostra set status_amostra = 'em_conferencia' where codigo_interno = '900002/2026';
     end $d$$q$);
select pg_temp.deve_falhar('técnico não insere amostra já aprovada',
  $q$insert into public.amostra (codigo_interno, data_hora_coleta, id_lote, status_amostra)
     values ('990002/2026', now(), (select max(id_lote) from public.lote_importacao), 'aprovada')$q$);
select pg_temp.deve_falhar('técnico não marca amostra como aprovada',
  $q$update public.amostra set status_amostra = 'aprovada' where codigo_interno = '900002/2026'$q$);
select pg_temp.deve_falhar('técnico não muda dados de amostra em conferência',
  $q$update public.amostra set data_hora_coleta = '2020-01-01' where codigo_interno = '900002/2026'$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.deve_falhar('coordenador não pula a conferência marcando a amostra direto',
  $q$update public.amostra set status_amostra = 'conferida' where codigo_interno = '900002/2026'$q$);
reset role;

-- 5. pendência não muda de lote nem de amostra
select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
insert into public.lote_importacao (nome_arquivo, hash_sha256, layout, versao_pipeline)
values ('alvo.xlsx', repeat('6', 64), 'amostra_resultado', '0.1.0');
insert into public.amostra (codigo_interno, id_ponto_coleta, data_hora_coleta, id_lote)
values ('990010/2026', (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'), now(),
        (select id_lote from public.lote_importacao where hash_sha256 = repeat('6', 64)));
insert into public.pendencia_importacao (id_lote, id_amostra, tipo, bloqueante, nivel_resolucao, mensagem)
select id_lote, id_amostra, 'unidade_divergente', true, 3, 'teste desvio' from public.amostra where codigo_interno = '990010/2026';
insert into public.lote_importacao (nome_arquivo, hash_sha256, layout, versao_pipeline)
values ('lixo.xlsx', repeat('8', 64), 'expedicao', '0.1.0');
select pg_temp.deve_falhar('técnico não desvia pendência de nível 3 para outro lote',
  $q$update public.pendencia_importacao set id_lote = (select id_lote from public.lote_importacao where hash_sha256 = repeat('8', 64)),
     id_amostra = null where mensagem = 'teste desvio'$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select pg_temp.deve_falhar('lote com pendência de nível 3 continua bloqueado',
  $q$select public.liberar_lote((select id_lote from public.lote_importacao where hash_sha256 = repeat('6', 64)))$q$);

-- 6. relatório só nasce em conferência, pelo liberar_lote
insert into public.lote_importacao (nome_arquivo, hash_sha256, layout, versao_pipeline)
values ('forja.xlsx', repeat('0', 64), 'expedicao', '0.1.0');
insert into public.amostra (codigo_interno, id_ponto_coleta, data_hora_coleta, id_lote)
values ('990001/2026', (select id_ponto_coleta from public.ponto_coleta where codigo_ponto = 'ETE-01'), now(),
        (select id_lote from public.lote_importacao where hash_sha256 = repeat('0', 64)));
select pg_temp.deve_falhar('coordenador não insere relatório já aprovado',
  $q$insert into public.relatorio (id_amostra, status_relatorio, parecer_conclusivo, parecer_final, aprovado_por, aprovado_em)
     values ((select id_amostra from public.amostra where codigo_interno = '990001/2026'), 'aprovado', 'favoravel', 'Atende',
             '00000000-0000-0000-0000-000000000003', now())$q$);
select pg_temp.deve_falhar('coordenador não insere relatório de amostra de lote não liberado',
  $q$insert into public.relatorio (id_amostra) values ((select id_amostra from public.amostra where codigo_interno = '990001/2026'))$q$);
select pg_temp.verifica('nenhum relatório criado por fora do liberar_lote',
  not exists (select 1 from public.relatorio r join public.amostra a using (id_amostra) where a.codigo_interno = '990001/2026'));
select pg_temp.verifica('liberar_lote continua criando o relatório',
  (select count(*) from public.liberar_lote((select id_lote from public.lote_importacao where hash_sha256 = repeat('0', 64)))) = 1);
select pg_temp.verifica('relatório e amostra em conferência',
  (select (r.status_relatorio, a.status_amostra) = ('em_conferencia', 'em_conferencia')
       from public.relatorio r join public.amostra a using (id_amostra) where a.codigo_interno = '990001/2026'));
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000003');
set role authenticated;
select pg_temp.deve_falhar('gerente não insere relatório já conferido por outro',
  $q$insert into public.relatorio (id_amostra, status_relatorio, conferido_por, conferido_em)
     values ((select id_amostra from public.amostra where codigo_interno = '70010'), 'conferido',
             '00000000-0000-0000-0000-000000000002', now())$q$);
reset role;

-- 7. registrar_evento: usuário ativo, permissão da ação e tamanho
select pg_temp.como('00000000-0000-0000-0000-000000000001');
set role authenticated;
select pg_temp.deve_falhar('técnico sem relatorio.exportar não grava EXPORT',
  $q$select public.registrar_evento('EXPORT', 'relatorio', null, '1 relatório(s): 1')$q$);
select pg_temp.deve_falhar('registrar_evento limita o tamanho da entidade',
  $q$select public.registrar_evento('LOGOUT', repeat('x', 500))$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000004');
set role authenticated;
select pg_temp.deve_falhar('usuário desativado não grava evento',
  $q$select public.registrar_evento('LOGOUT', 'usuario')$q$);
reset role;
select pg_temp.como('00000000-0000-0000-0000-000000000002');
set role authenticated;
select public.registrar_evento('EXPORT', 'relatorio', null, '1 relatório(s): 1');
reset role;
select pg_temp.verifica('coordenador grava EXPORT',
  exists (select 1 from public.auditoria where acao = 'EXPORT' and id_usuario = '00000000-0000-0000-0000-000000000002'));

-- ---------------- estrutura ----------------
select pg_temp.verifica('todas as tabelas do schema public com RLS ligado e forçado',
  not exists (select 1 from pg_class c join pg_namespace n on n.oid = c.relnamespace
              where n.nspname = 'public' and c.relkind = 'r' and not (c.relrowsecurity and c.relforcerowsecurity)));
select pg_temp.verifica('anon sem EXECUTE em funções além das de login',
  not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
              where n.nspname = 'public' and has_function_privilege('anon', p.oid, 'execute')
                and p.proname not in ('reservar_tentativa', 'liberar_tentativa', 'hash_email', 'pode_enviar_codigo')),
  (select string_agg(p.proname, ', ') from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public' and has_function_privilege('anon', p.oid, 'execute')
     and p.proname not in ('reservar_tentativa', 'liberar_tentativa', 'hash_email', 'pode_enviar_codigo')));

-- ---------------- resumo ----------------
select n, case when ok then 'PASSOU' else 'FALHOU' end as status, teste, left(detalhe, 90) as detalhe
from resultado_teste order by n;
select count(*) filter (where ok) as passaram, count(*) filter (where not ok) as falharam from resultado_teste;
