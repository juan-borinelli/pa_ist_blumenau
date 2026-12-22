-- =====================================================================
-- 0024 · Bloqueio por força bruta sem negar acesso ao dono da conta
-- (auditoria de segurança de 21/12/2026, achados 1, 2, 4 e 5).
--
-- Antes: um contador só, por e-mail, gravado por registrar_falha_login
-- (anon). Quem digitasse o e-mail de alguém 5 vezes bloqueava o login,
-- o código de recuperação e até a troca de senha de quem já estava logado.
-- Além disso, conferir e gravar eram passos separados: sessões em paralelo
-- ganhavam mais de 5 palpites.
--
-- Agora:
-- - três contadores separados (coluna tipo):
--     senha  · login, por e-mail;
--     codigo · código de recuperação, por e-mail; zera quando um código
--              novo é pedido (pode_enviar_codigo), então senha errada de
--              terceiros não impede o dono de recuperar a conta;
--     troca  · senha atual errada na troca de senha logado, por usuário
--              (auth.uid()), então só a própria sessão afeta esse contador;
-- - reservar_tentativa confere e grava a tentativa no mesmo passo, com
--   trava por chave (mesmo padrão de pode_enviar_codigo): a reserva já
--   conta como falha até o sucesso ser registrado;
-- - liberar_tentativa devolve a reserva quando o Supabase Auth respondeu
--   429/5xx (não foi senha nem código errado);
-- - registrar_falha_login e login_bloqueado deixam de existir.
--
-- Limite que continua: com o app atrás de um IP só, o contador de senha
-- por e-mail ainda pode ser disparado por quem digitar o e-mail no login.
-- A saída do dono é o código de recuperação, que agora não é barrado por
-- esse contador e, quando dá certo, já entra no app (login.py).
-- =====================================================================

alter table public.tentativa_login
  add column tipo text not null default 'senha'
  constraint tentativa_login_tipo_ck check (tipo in ('senha', 'codigo', 'troca'));
comment on column public.tentativa_login.tipo is
  'senha (login), codigo (código de recuperação) ou troca (senha atual na troca logado).';
comment on column public.tentativa_login.email_hash is
  'Chave do contador: hash_email(e-mail) para senha e codigo; ''usuario:'' || id do usuário para troca.';

drop index public.tentativa_login_idx;
create index tentativa_login_idx on public.tentativa_login (email_hash, tipo, quando desc);

-- Contagem interna (ninguém chama de fora). volatile: dentro de reservar_tentativa,
-- precisa enxergar o que reservas anteriores do mesmo comando já gravaram.
create or replace function public.tentativa_bloqueada(p_chave text, p_tipo text)
returns boolean
language sql volatile security definer
set search_path = public
as $$
  select count(*) >= 5
  from tentativa_login t
  where t.email_hash = p_chave
    and t.tipo = p_tipo
    and not t.sucesso
    and t.quando > greatest(
      now() - interval '15 minutes',
      coalesce((select max(s.quando) from tentativa_login s
                where s.email_hash = p_chave and s.tipo = p_tipo and s.sucesso), '-infinity'),
      case when p_tipo = 'codigo'
           then coalesce((select max(e.quando) from envio_codigo e where e.email_hash = p_chave), '-infinity')
           else '-infinity'::timestamptz end);
$$;
revoke execute on function public.tentativa_bloqueada(text, text) from public, anon, authenticated;

-- Confere o limite e grava a tentativa (como falha) num passo só.
-- Devolve o id da reserva, ou null se o contador já está no limite.
create or replace function public.reservar_tentativa(p_tipo text, p_email text default null)
returns bigint
language plpgsql security definer
set search_path = public
as $$
declare
  v_chave text;
  v_id bigint;
begin
  if p_tipo = 'troca' then
    if auth.uid() is null then raise exception 'Troca de senha exige usuário autenticado'; end if;
    v_chave := 'usuario:' || auth.uid()::text;
  elsif p_tipo in ('senha', 'codigo') then
    if coalesce(trim(p_email), '') = '' then raise exception 'E-mail obrigatório'; end if;
    v_chave := hash_email(p_email);
  else
    raise exception 'Tipo de tentativa inválido: %', p_tipo;
  end if;
  perform pg_advisory_xact_lock(hashtext('tentativa:' || p_tipo || ':' || v_chave));
  if tentativa_bloqueada(v_chave, p_tipo) then
    return null;
  end if;
  insert into tentativa_login (email_hash, sucesso, tipo) values (v_chave, false, p_tipo)
  returning id_tentativa into v_id;
  return v_id;
end $$;

-- Devolve uma reserva recente quando o Supabase Auth recusou por limite (429) ou falha (5xx).
-- Só apaga falha com menos de 2 minutos: não serve para limpar o histórico.
create or replace function public.liberar_tentativa(p_id bigint)
returns void
language sql security definer
set search_path = public
as $$
  delete from tentativa_login
  where id_tentativa = p_id and not sucesso and quando > now() - interval '2 minutes';
$$;

-- Senha atual conferida na troca logado: zera o contador da troca do próprio usuário.
create or replace function public.concluir_troca_senha()
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if auth.uid() is null then raise exception 'Usuário não autenticado'; end if;
  insert into tentativa_login (email_hash, sucesso, tipo) values ('usuario:' || auth.uid()::text, true, 'troca');
end $$;

-- Senha redefinida pelo código: o código prova a posse do e-mail, então encerra
-- os bloqueios de senha e de código e grava SENHA_REDEFINIDA.
create or replace function public.registrar_senha_redefinida()
returns void
language plpgsql security definer
set search_path = public
as $$
declare v_email text;
begin
  select email into v_email from auth.users where id = auth.uid();
  if v_email is null then raise exception 'Usuário não autenticado'; end if;
  insert into tentativa_login (email_hash, sucesso, tipo)
  values (hash_email(v_email), true, 'senha'), (hash_email(v_email), true, 'codigo');
  insert into auditoria (id_usuario, acao, entidade) values (auth.uid(), 'SENHA_REDEFINIDA', 'usuario');
end $$;

drop function public.registrar_falha_login(text);
drop function public.login_bloqueado(text);

revoke execute on function public.reservar_tentativa(text, text) from public;
revoke execute on function public.liberar_tentativa(bigint) from public;
revoke execute on function public.concluir_troca_senha() from public, anon;
revoke execute on function public.registrar_senha_redefinida() from public, anon;
grant execute on function public.reservar_tentativa(text, text) to anon, authenticated;
grant execute on function public.liberar_tentativa(bigint) to anon, authenticated;
grant execute on function public.concluir_troca_senha() to authenticated;
grant execute on function public.registrar_senha_redefinida() to authenticated;
