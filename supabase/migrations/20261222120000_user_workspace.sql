-- KnowledgeX user-owned documents and chat history.
create extension if not exists pgcrypto;

create table if not exists public.documents (
  id uuid primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  filename text not null,
  content_type text not null,
  file_size_bytes bigint not null check (file_size_bytes between 0 and 20971520),
  page_count integer not null default 0 check (page_count >= 0),
  extracted_character_count bigint not null default 0 check (extracted_character_count >= 0),
  stage text not null default 'uploaded' check (stage in ('uploaded', 'processed', 'embedded', 'indexed')),
  storage_path text not null unique,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists documents_user_updated_idx
  on public.documents (user_id, updated_at desc);

alter table public.documents enable row level security;
drop policy if exists "Users can read their documents" on public.documents;
create policy "Users can read their documents" on public.documents
  for select to authenticated using ((select auth.uid()) = user_id);
drop policy if exists "Users can add their documents" on public.documents;
create policy "Users can add their documents" on public.documents
  for insert to authenticated with check ((select auth.uid()) = user_id);
drop policy if exists "Users can update their documents" on public.documents;
create policy "Users can update their documents" on public.documents
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
drop policy if exists "Users can remove their documents" on public.documents;
create policy "Users can remove their documents" on public.documents
  for delete to authenticated using ((select auth.uid()) = user_id);

create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null default 'New chat' check (char_length(title) between 1 and 120),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists conversations_user_updated_idx
  on public.conversations (user_id, updated_at desc);
alter table public.conversations enable row level security;
drop policy if exists "Users can read their conversations" on public.conversations;
create policy "Users can read their conversations" on public.conversations
  for select to authenticated using ((select auth.uid()) = user_id);
drop policy if exists "Users can add their conversations" on public.conversations;
create policy "Users can add their conversations" on public.conversations
  for insert to authenticated with check ((select auth.uid()) = user_id);
drop policy if exists "Users can update their conversations" on public.conversations;
create policy "Users can update their conversations" on public.conversations
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
drop policy if exists "Users can delete their conversations" on public.conversations;
create policy "Users can delete their conversations" on public.conversations
  for delete to authenticated using ((select auth.uid()) = user_id);

create table if not exists public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null check (char_length(content) between 1 and 32000),
  citations jsonb not null default '[]'::jsonb check (jsonb_typeof(citations) = 'array'),
  created_at timestamptz not null default now()
);
create index if not exists chat_messages_conversation_created_idx
  on public.chat_messages (conversation_id, created_at);
alter table public.chat_messages enable row level security;
drop policy if exists "Users can read their messages" on public.chat_messages;
create policy "Users can read their messages" on public.chat_messages
  for select to authenticated using (
    (select auth.uid()) = user_id and exists (
      select 1 from public.conversations c
      where c.id = conversation_id and c.user_id = (select auth.uid())
    )
  );
drop policy if exists "Users can add their messages" on public.chat_messages;
create policy "Users can add their messages" on public.chat_messages
  for insert to authenticated with check (
    (select auth.uid()) = user_id and exists (
      select 1 from public.conversations c
      where c.id = conversation_id and c.user_id = (select auth.uid())
    )
  );
drop policy if exists "Users can delete their messages" on public.chat_messages;
create policy "Users can delete their messages" on public.chat_messages
  for delete to authenticated using ((select auth.uid()) = user_id);

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'user-documents', 'user-documents', false, 20971520,
  array[
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'text/plain', 'text/markdown'
  ]
)
on conflict (id) do update set public = false, file_size_limit = 20971520,
  allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "Users can read their document objects" on storage.objects;
create policy "Users can read their document objects" on storage.objects
  for select to authenticated using (
    bucket_id = 'user-documents' and (storage.foldername(name))[1] = (select auth.uid())::text
  );
drop policy if exists "Users can add their document objects" on storage.objects;
create policy "Users can add their document objects" on storage.objects
  for insert to authenticated with check (
    bucket_id = 'user-documents' and (storage.foldername(name))[1] = (select auth.uid())::text
  );
drop policy if exists "Users can update their document objects" on storage.objects;
create policy "Users can update their document objects" on storage.objects
  for update to authenticated using (
    bucket_id = 'user-documents' and (storage.foldername(name))[1] = (select auth.uid())::text
  ) with check (
    bucket_id = 'user-documents' and (storage.foldername(name))[1] = (select auth.uid())::text
  );
drop policy if exists "Users can delete their document objects" on storage.objects;
create policy "Users can delete their document objects" on storage.objects
  for delete to authenticated using (
    bucket_id = 'user-documents' and (storage.foldername(name))[1] = (select auth.uid())::text
  );
