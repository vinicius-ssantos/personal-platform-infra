# VPS-M2 — Adoção de VPS existente

Separar metadados externos do provider Hetzner legado; guardar plano/state
local sem credenciais; validar ausência de mudanças destrutivas. Preparar
diretórios mínimos com Ansible idempotente e rollback restrito a diretórios
vazios próprios. Nenhuma instalação de K3s, mudança de autenticação ou
provisionamento de cloud. API Hostinger não integrada nesta etapa.
