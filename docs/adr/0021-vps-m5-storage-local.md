# ADR — Exceção de armazenamento local para M5 na VPS Hostinger

Status: aceito para o escopo sintético da M5; produção condicionada à M6.

O ADR 0002 de 2026-05-29 permanece válido para serviços externos existentes. A nova VPS exige uma camada local PostgreSQL/pgvector e Redis para qualificação em ambiente sintético, conforme roadmap VPS-M5. A exceção é restrita ao namespace data, ao nó srv2278915, a dois volumes Retain e aos testes M5. Não autoriza migração de produção, substituição de Supabase/Upstash ou desativação de backups. Dados reais somente após M6 qualificar restauração externa. Não há redundância de nó e os PVs locais não impõem quota física. Quotas de computação são redistribuídas de namespaces ociosos sem ampliar orçamento.
