# M6 — Tarefas
- [x] Inventariar dependências e baseline de observabilidade/backup.
- [x] Identificar divergência de quota e ausência de configuração de destino/canal no .env consultado.
- [x] Implementar ensaio independente de dump PostgreSQL sintético criptografado e restore isolado.
- [x] Confirmar conclusão do ensaio e registrar resultado.
- [x] Qualificar M4.
- [x] Definir owner, destino externo, custódia de chave e retenção.
- [x] Ensaio sintético Redis AOF criptografado, restauração e ACL.
- [x] Qualificar captura externa e restauração isolada de PostgreSQL, Redis AOF e estado K3s.
- [ ] Guardar uma cópia independente da nova chave privada fora da estação do operador.
- [x] Preparar overlay isolado de observabilidade, fixar imagens e validar orçamento/rede estaticamente.
- [x] Qualificar implantação, métricas, logs, retenção configurada e alertas; confirmar entrega da notificação externa de saúde do túnel.
- [x] Integrar evidências e encerrar milestone.

Limites acompanhados em `docs/vps-m6-live-qualification-20261217.md`: alerta de falha do ciclo escreve no journal local; email externo específico para backup continua pendente. O vencimento de 30 dias do lifecycle também ainda não transcorreu. A M6 atende ao critério de retenção configurada, mas não atesta expiração já observada.
