# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Uso local inicialmente. Administradores configuram provedores de IA e cadastros; gestores e operadores consultam dados da própria empresa.

## Product Purpose

Aplicação independente para análise de conversas, com PostgreSQL próprio. Pode funcionar apenas com conversas, sem CRM ou Hub Integrador. O SQLite do integrador é um conector opcional e não uma dependência para login ou persistência.

## Operating Context

Python/FastAPI e React/TypeScript, conforme Fullstack.md. PostgreSQL armazena todos os dados próprios. A integração opcional consulta apenas ../integracao_vcom_cobmais, em modo somente leitura. Outros projetos estão fora do escopo.

## Capabilities and Constraints

Configuração de Gemini e ChatGPT/OpenAI; login local por usuário e senha; acesso opcional com credenciais do integrador. Sessões próprias de 12 horas, isoladas pela origem. Empresas, usuários, configurações, conversas, mensagens e análises possuem tabelas PostgreSQL próprias. Consulta administrativa ao SQLite fica separada dos cadastros nativos.

A tela principal exibe Nome, Telefone, Operador e Tabulação atribuída. A coleta recupera conversas encerradas hoje (Brasília), concluídas e sem classificação na FLW, com limite de 1 a 100 mensagens por empresa (padrão 10). Os textos são mascarados e criptografados no PostgreSQL. A classificação pode ser iniciada manualmente ou pelo agendamento semanal configurado na empresa, que busca novas conversas antes de classificar. A regra de mínimo de mensagens por empresa evita chamadas à IA quando não há interação suficiente e usa a classificação padrão. A tabela exibe identificação protegida do contato e do operador, com consulta paginada das mensagens e justificativa da classificação. Nenhum dado fictício é apresentado como resultado real.

Credenciais e conteúdo de análises são criptografados. O PostgreSQL recebe migrações versionadas. Os SQLite próprios da versão anterior podem ser importados explicitamente, preservando os originais e sem copiar registros do banco do integrador.

## Evidence on Hand

Esquema e serviços de referência em ../integracao_vcom_cobmais. Aplicação em src/ e frontend/, testes em tests/, padrões em Fullstack.md.

## Product Principles

1. Funcionar sem o integrador.
2. Manter PostgreSQL próprio e SQLite opcional com papéis separados.
3. Preservar dados, credenciais e isolamento entre empresas e origens.
4. Exibir somente interpretações reais e explicar falhas de conexão.

## Importação de configurações
Botão administrativo para importar empresas, contas FLW, adapters/segredos CRM, tabulações e campos do SQLite para o PostgreSQL. Consultas regulares de empresas usam PostgreSQL. Importação explícita, atômica, criptografada e repetível com remapeamento de IDs; não inclui usuários, senhas de acesso ou históricos.
