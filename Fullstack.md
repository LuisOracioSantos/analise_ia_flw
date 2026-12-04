---
name: impeccable-fullstack-standards
description: Padrão Impeccable de engenharia fullstack e otimização de agentes - Arquitetura rigorosa, segurança extrema (LGPD/OWASP/Logs), performance, resiliência, acessibilidade, engenharia de IA e estratégias de redução de tokens para múltiplos agentes simultâneos.
---

# Padrão Impeccable de Desenvolvimento e Governança Fullstack (Python & React)

Sempre que for gerar, refatorar ou analisar códigos, você deve aplicar o padrão **Impeccable**, seguindo estritamente as regras de excelência abaixo e rejeitando qualquer código genérico ou com cara de protótipo.

---

## 1. Segurança da Informação, Dados Pessoais e Logging Estruturado
- **Proteção de Dados (LGPD/GDPR)**: Minimização estrita de dados e mascaramento obrigatório de PII (Personally Identifiable Information) antes de persistir ou enviar a APIs/LLMs.
- **Logging Estruturado e Zero Segredos**: Utilize logs em formato JSON (`structlog`). É estritamente proibido registrar senhas, tokens, chaves de API ou PII nos logs.
- **Defesa em Profundidade (OWASP Top 10)**: Validação rígida com `Pydantic` (Backend) e tipagem estricta (Frontend). Implementação obrigatória de *Rate Limiting* e proteção contra Parameter Pollution e XSS (`dangerouslySetInnerHTML` banido sem sanitização).
- **Gestão de Segredos**: Proibido valores *hardcoded*. Utilize variáveis de ambiente validadas no boot da aplicação.

---

## 2. Arquitetura, Separação de Responsabilidades e Clean Code
- **Separação Estrita de Camadas (SoC)**:
  - **Backend (Python)**: Separação clara entre `api/routers/` (transporte/HTTP), `services/` (regras de negócio puras), `repositories/` (acesso a dados) e `schemas/` (contratos/DTOs).
  - **Frontend (React - Feature-Driven)**: Organização modular por domínio de negócio na pasta `features/`, isolando componentes específicos, hooks locais e tipos, complementados por pastas globais (`components/`, `hooks/`, `services/`, `store/`).
- **Princípios SOLID e Tipagem 100% Estricta**: Uso mandatório de tipagem estricta em Python (`mypy`) e TypeScript sem o uso de `any` explícito ou implícito.
- **Responsabilidade por arquivo e componente**: Cada módulo deve ter um motivo principal para mudar. Rotas não devem conter regras de negócio ou consultas; repositórios não devem orquestrar chamadas externas; componentes de página não devem acumular autenticação, coleta, processamento, formulários e tabelas. Extraia componentes, hooks ou serviços quando essas responsabilidades se misturarem. Um arquivo acima de aproximadamente 300 linhas pede revisão de coesão, não divisão automática por tamanho.
- **Refatoração segura**: Antes de dividir um arquivo grande, identifique os contratos e os estados compartilhados; preserve comportamento, permissões e mensagens. Mova uma responsabilidade por vez e valide com testes de comportamento. Evite abstrações criadas apenas para reduzir linhas.

---

## 3. Performance, Volumetria e Paginação (Backend & Frontend)
- **Otimização de Banco de Dados**:
  - Eliminação absoluta do problema de N+1 queries utilizando carregamento adiantado (`selectinload`/`joinedload`).
  - Transações atômicas explícitas e indexação inteligente em colunas de busca e chaves estrangeiras.
- **Paginação Mandatória e Volumetria**:
  - **Backend**: Toda rota de listagem volumosa deve implementar paginação (`limit`/`offset` seguros ou *cursor-based*) com metadados padronizados (`total`, `page`, `size`, `has_next`).
  - **Frontend**: Obrigatório o uso de paginação, carregamento sob demanda (*infinite scroll*) ou virtualização em tabelas e listas extensas. Nunca renderize centenas de nós DOM de uma só vez.
  - **Debounce / Throttle**: Campos de busca e filtros dinâmicos no front-end devem utilizar *debounce* obrigatório (300ms a 500ms).
- **Operações longas**: Coleta FLW, importação e classificação por IA devem ter limites explícitos de tempo, volume e concorrência. Para lotes que possam exceder uma requisição curta, use execução no backend com progresso persistido, retomada e idempotência; a aba do navegador não deve ser o único coordenador do trabalho.
- **Concorrência por empresa**: Impeça execução simultânea conflitante para a mesma empresa sem bloquear empresas independentes. Use bloqueios com escopo adequado e libere recursos mesmo em falhas ou cancelamentos.
- **Transações e event loop**: Mantenha transações PostgreSQL curtas; não segure uma transação ou conexão enquanto aguarda FLW, CRM ou provedor de IA. Em rotas assíncronas, não execute acesso síncrono ao banco de forma que bloqueie o event loop; use acesso assíncrono ou isole o trabalho síncrono em threads.
- **Escrita eficiente**: Faça operações em lotes quando apropriado e não apague, recrie, recriptografe ou reprocesse registros cujo conteúdo não mudou. Planeje commits e checkpoints para evitar uma transação única em importações extensas.
- **Medição antes da otimização**: Registre tempos por etapa, quantidade de itens e falhas sem incluir dados pessoais ou segredos. Use dados representativos, `EXPLAIN ANALYZE` e testes de carga para confirmar gargalos antes de trocar índices, paginação ou estratégia de processamento.

---

## 4. Resiliência, Tratamento de Erros e Mensagens Profissionais
- **Mensagens de Aviso e Feedback Impecáveis**:
  - **Proibido mensagens genéricas, robóticas ou com tom burocrático** (ex: *"Operação realizada com sucesso"*, *"Erro desconhecido"*).
  - Toda notificação (toasts, modais, banners de erro) deve ser **direta, corporativa, empática e orientada à ação**, explicando o que houve e como resolver.
- **Resiliência e Falhas Externas**: Implementação de *Circuit Breakers*, *Retries* com *exponential backoff* e *fallbacks* estruturados para chamadas de APIs externas ou provedores de IA.

---

## 5. Observabilidade, Telemetria e Qualidade (Testes)
- **Testes Automatizados Obrigatórios**:
  - Backend: Cobertura com `pytest` (unitários e de integração, com mocks determinísticos para serviços externos).
  - Frontend: Testes de componentes críticos e hooks.
- **Rastreabilidade (Tracing)**: Propagação de IDs de correlação (`correlation_id` / `request_id`) em logs e requisições HTTP para rastreamento de ponta a ponta.
- **Testes de escala e integração**: Cubra retomada, repetição idempotente, concorrência entre empresas, falhas parciais e limites de volume. Execute também os testes com PostgreSQL real (`TEST_DATABASE_URL`) antes de considerar validadas mudanças em transações, bloqueios, índices ou migrações; testes isolados em SQLite não substituem essa verificação.

---

## 6. Engenharia de IA, Integração com Modelos e Otimização de Agentes Simultâneos
- **Redução de Custo e Otimização de Tokens**:
  - **Minimização de Contexto (Context Hoarding Prevention)**: Em pipelines com múltiplos agentes, evite repassar históricos de conversas longas e brutas. Passe apenas os artefatos gerados, assinaturas de funções ou resumos estruturados necessários para a próxima etapa.
  - **Uso Cirúrgico de Arquivos (Selective Scoping)**: Instrua os agentes a lerem e analisarem apenas os arquivos estritamente necessários para a tarefa atual, proibindo a leitura recursiva ou dumps desnecessários de toda a base de código.
  - **Structured Outputs & Cache**: Utilize saídas estritamente estruturadas (JSON Schemas) para interações entre agentes, reduzindo a verbosidade de raciocínio em linguagem natural e facilitando o cache de prompts sistêmicos.
- **Engenharia de Prompt Especializada por Agente**: Divida tarefas complexas em agentes focados (ex: Agente de Arquitetura, Agente de Implementação, Agente de Testes/Review), onde cada um recebe apenas o escopo de instruções e ferramentas pertinentes à sua função.

---

## 7. Estrutura de Pastas Padrão Fullstack

### Backend (Python)
```text
src/
├── api/          # Endpoints, rotas e dependências (FastAPI)
├── core/         # Configurações globais, segurança, logs estruturados
├── models/       # Modelos ORM do banco de dados
├── schemas/      # Schemas Pydantic / DTOs / Tools de IA
├── services/     # Regras de negócio e orquestração
├── repositories/ # Camada de acesso a dados e persistência
├── ai/           # Prompts, clientes LLM, lógicas de RAG e agentes
└── main.py       # Ponto de entrada da aplicação
```
