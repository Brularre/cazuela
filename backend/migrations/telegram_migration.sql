alter table users
    alter column phone drop not null,
    add column if not exists telegram_id bigint unique;

alter table users
    drop constraint if exists users_has_channel;
alter table users
    add constraint users_has_channel
    check (phone is not null or telegram_id is not null);

create table if not exists login_links (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references users(id) on delete cascade,
    token_hash text not null unique,
    expires_at timestamptz not null,
    created_at timestamptz not null default now()
);

alter table login_links enable row level security;
