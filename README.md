# Análise IA · FLW

Aplicação **Python/FastAPI + React/TypeScript**, com **PostgreSQL próprio** e **conector SQLite opcional** ao Hub Integrador. Funciona sem o integrador: usuários, sessões, empresas, credenciais, configurações de IA e resultados pertencem ao PostgreSQL.

## Os dois bancos

| Base | Papel | Escrita |
|---|---|---|
| PostgreSQL | Dados e funcionamento do Analise_ia_flw | Exclusiva da aplicação |
| SQLite do integrador | Consulta opcional a empresas, usuários, CRM, tabulações e campos FLW | Somente leitura |

Conectar ou desconectar o SQLite não substitui o PostgreSQL e não apaga seus dados. Um SQLite ausente ou indisponível não impede o **login local**, a configuração de IA ou a consulta de resultados. O acesso com credenciais do integrador exige esse SQLite, quando escolhido explicitamente na tela de login.

## Executar localmente

Requer Python 3.12+, Node.js 20.19+ (ou 22.12+) e Docker Desktop ativo, ou um PostgreSQL existente.
Dentro de `Analise_ia_flw`:

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python scripts/preparar_postgres.py
docker compose up -d --wait postgres
.venv/bin/python scripts/configurar.py --independente
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/uvicorn src.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Abra [http://localhost:8000](http://localhost:8000). O configurador pede o usuário e a senha do **primeiro administrador local**, armazena apenas o hash scrypt e não sobrescreve usuários existentes. Não há senha padrão nem cadastro público.

`scripts/preparar_postgres.py` gera senha de banco e chave de criptografia, salva `.env` com permissões `0600`, preserva valores existentes e não imprime segredos. O PostgreSQL do Compose atende somente em `127.0.0.1:55432`, com volume persistente próprio `analise_ia_flw_analise_ia_postgres` (o prefixo depende do nome Compose).

Para usar PostgreSQL já existente, configure `DATABASE_URL` no `.env`, usando o driver `postgresql+psycopg`, com usuário, senha, host, porta e banco. A aplicação cria o **esquema e as tabelas**; o banco PostgreSQL e seu usuário precisam existir. O Compose os cria no primeiro boot com `POSTGRES_DB`, `POSTGRES_USER` e `POSTGRES_PASSWORD`. O usuário da aplicação precisa de permissão de criação de tabelas no banco dedicado.

Nunca publique a porta do PostgreSQL na rede. Não remova o volume para atualizar a aplicação. Guarde backup do PostgreSQL e de `ENCRYPTION_KEY`: a perda da chave exige restaurá-la ou recadastrar credenciais.

## Docker completo

```sh
.venv/bin/python scripts/preparar_postgres.py
docker compose up -d --build
```

O serviço da aplicação aguarda o PostgreSQL ficar saudável. Para provisionamento sem terminal interativo, configure `INITIAL_ADMIN_USERNAME` e `INITIAL_ADMIN_PASSWORD` no `.env` antes do primeiro boot. A senha precisa ter entre 12 e 1024 caracteres. Remova essas variáveis após criar o administrador; elas nunca substituem uma senha existente.

O Compose padrão **não monta o integrador**. Para rodar com o conector SQLite:

```sh
docker compose -f compose.yaml -f compose.integrador.yaml up -d --build
```

O segundo arquivo monta `../integracao_vcom_cobmais` em modo de leitura e configura o caminho do SQLite no container.

## Conectar SQLite opcional

No uso local:

```sh
.venv/bin/python scripts/configurar.py --integrador ../integracao_vcom_cobmais/integracao.db
```

O comando valida o arquivo antes de salvar `SOURCE_DB_PATH`. Reinicie a aplicação. Ele não importa usuários ou registros para o PostgreSQL e não altera o login local.

Para desligar o conector:

```sh
.venv/bin/python scripts/configurar.py --sem-integrador
```

O PostgreSQL e seus dados permanecem intactos. A aba **Integrador** mostra a situação do PostgreSQL e, separadamente, a do SQLite. Administradores podem consultar empresas do integrador por essa aba.

O SQLite usa URI `mode=ro` e `PRAGMA query_only=ON`. Um arquivo ativo em WAL deve ser lido junto de seus arquivos `-wal` e `-shm`, sem copiar apenas o `.db`. A aplicação não executa migrações, consertos ou gravações no integrador.

## Login e permissões

- **Usuário local · PostgreSQL:** sempre disponível, independente do conector. A opção padrão é `AUTH_MODE=local`.
- **Usuário do integrador · SQLite:** aparece se o conector foi configurado. Mantém compatibilidade com o hash scrypt do Node.js. `AUTH_MODE=integrador` pode definir essa opção como padrão, sem remover o acesso local.
- Sessões têm duração de 12 horas; apenas o hash do token é guardado no PostgreSQL. O navegador usa uma chave própria de `localStorage` para restaurar a sessão.
- A cada requisição são verificados usuário ativo, perfil e empresa ativa na origem do acesso. Logout revoga o token.
- Usuários locais e externos com o mesmo ID não compartilham sessões, empresas ou resultados.
- Admin configura a IA; gestor/operador consultam somente sua própria empresa. Consulta administrativa ao SQLite é separada dos cadastros nativos, para impedir mistura de IDs.
- Não existe cadastro público. `POST /api/companies` e `POST /api/users` exigem administrador **local** para criar cadastros PostgreSQL. As telas de edição desses cadastros ainda não estão implementadas.

No primeiro acesso sem administrador local, execute o configurador. Um administrador externo pode continuar acessando as configurações de IA pela opção do integrador enquanto o administrador local é preparado.

## Tabelas PostgreSQL e migrações

| Tabelas | Conteúdo |
|---|---|
| `empresas`, `usuarios` | Empresas e usuários próprios |
| `crms`, `tabulacoes_mapeamento`, `camposintegracao` | Configuração nativa de integração, opcional para análise de conversas |
| `ai_providers` | Modelos, habilitação, timeout e chaves criptografadas |
| `auth_sessions` | Sessões locais e do integrador, isoladas por origem |
| `conversas`, `mensagens` | Estrutura para coleta de conversas sem depender de CRM, com conteúdo criptografado |
| `analises_conversas` | Resultados criptografados, separados por origem/empresa/conversa |
| `schema_migrations`, `legacy_imports` | Controle de versão e importações legadas |

Migrações versionadas em `src/db/migrations/` rodam transacionalmente na inicialização. Um advisory lock PostgreSQL evita aplicação concorrente. Reiniciar não recria os dados. Mudanças futuras devem usar uma nova versão de migração. Os resultados e sessões não possuem FK direta para IDs do SQLite externo: esses IDs pertencem a outra origem; a separação é feita por namespace de origem e empresa.

## Preservar os dados dos SQLite antigos desta aplicação

Se já havia `data/analise_ia.db` e/ou `data/cadastros.db`, interrompa a versão antiga antes de importar e mantenha a mesma `ENCRYPTION_KEY`:

```sh
.venv/bin/python scripts/migrar_sqlite_local.py
```

O PostgreSQL precisa estar acessível. A importação é explícita, transacional, usa lotes de 100 registros e não sobrescreve tabelas de destino que já contenham dados. Preserva IDs e vínculos, hashes de senha locais e chaves de IA criptografadas; converte a proteção das credenciais locais FLW/CRM e ajusta as sequências PostgreSQL. Repetir uma importação concluída não duplica registros.

São importados somente os arquivos antigos **deste projeto**. O caminho configurado em `SOURCE_DB_PATH` é recusado como origem de importação. Os SQLite originais não são removidos ou alterados; sessões antigas não são importadas. Depois da migração, o banco próprio utilizado em produção é exclusivamente PostgreSQL. `APP_DB_PATH` e `STANDALONE_DB_PATH` passam a ser apenas caminhos de origem para migração legada.

## Provedores de IA e tela principal

Gemini e ChatGPT/OpenAI possuem configurações globais independentes. Salve a chave e o modelo antes de testar. Campo de chave vazio preserva a chave salva; **Remover** exclui a configuração. O teste envia uma mensagem sintética, sem dados de clientes, e pode consumir créditos da API.

Referências: [OpenAI Responses](https://developers.openai.com/api/docs/guides/responses), [Gemini generateContent](https://ai.google.dev/api/generate-content).

A primeira tela mostra Nome, Telefone, Operador e Tabulação atribuída, com paginação e atualização. O contrato `AnalysisResult` recebe resultados concluídos pela IA ou pela regra local; não há inserção manual exposta como interpretação da IA.

A coleta de conversas e a classificação por IA funcionam com o PostgreSQL próprio, sem depender de CRM ou SQLite externo. Em **Classificações por empresa**, é possível marcar uma classificação ativa como padrão; ao marcar outra na mesma empresa, a anterior deixa de ser padrão. Quando a IA responde que não há classificação adequada, o sistema usa essa opção. Falhas de conexão ou do provedor continuam sendo exibidas como erro. Sem uma opção padrão, a conversa permanece para revisão. O sistema não envia tabulações automaticamente ao CRM.

Em **Empresas**, um administrador local pode definir o número mínimo de mensagens trocadas para usar IA. A chamada ao provedor só ocorre se a amostra tiver mais mensagens que esse número e incluir texto do operador e do cliente. Caso contrário, a classificação padrão é aplicada localmente, sem cobrança do provedor. O mínimo começa em 0 para preservar empresas já cadastradas; mesmo assim, conversas de um lado só usam a regra local. Se não houver padrão, o processamento pede sua configuração. Para um mínimo de 10, configure a coleta para recuperar pelo menos 11 mensagens por conversa.

Na mesma tela, **Execução automática** permite escolher os dias da semana e o horário de Brasília por empresa. O agendamento começa desativado. Quando ativado, a aplicação busca as conversas concluídas e sem classificação na FLW no dia programado e processa as pendentes com as regras de IA e classificação padrão da empresa. O PostgreSQL guarda a página de coleta, a última conversa processada e o resultado da execução para retomar falhas sem repetir uma execução concluída. A tela mostra a data, os totais e eventuais falhas da última execução. O serviço precisa estar em funcionamento no horário escolhido; se iniciar mais tarde no mesmo dia, executa a tarefa pendente.

## Testes

```sh
.venv/bin/pytest -q
.venv/bin/python scripts/test_postgres.py
.venv/bin/mypy src
.venv/bin/ruff check src scripts tests
npm --prefix frontend test
npm --prefix frontend run build
```

Os testes de contrato usam um SQLite temporário através do SQLAlchemy, com `ENVIRONMENT=test` explícito. Essa opção é recusada na configuração normal da aplicação; não há fallback de produção para SQLite próprio.

`scripts/test_postgres.py` usa o PostgreSQL configurado e cria schemas temporários exclusivos, descartados ao final. Confere login, persistência, migrações, importação legada e coexistência com o SQLite. Não altera o esquema de produção nem os dados do integrador. A saída de teste usa traceback curto para evitar exibição de parâmetros de conexão.

Para desenvolver a interface, mantenha o backend em 8000 e execute `npm --prefix frontend run dev`. O Vite encaminha `/api` ao backend; o build de produção é servido pelo FastAPI.

## Estrutura

- `src/db/`, `src/models/`: conexão PostgreSQL, tabelas e migrações.
- `src/repositories/`: persistência própria via SQLAlchemy e conector SQLite somente leitura.
- `src/services/`: autenticação, regras e importação legada.
- `src/api/routers/`: contratos HTTP e permissões.
- `src/ai/`: provedores e resiliência.
- `frontend/src/features/`: análises e configurações.

### Provisionamento inicial com senha aleatória

Para criar automaticamente o primeiro administrador, sem escolher ou imprimir uma senha padrão:

```sh
.venv/bin/python scripts/provisionar_admin.py
```

A senha aleatória é salva em `INITIAL_ADMIN_PASSWORD` no `.env` com permissão `0600`; o usuário está em `INITIAL_ADMIN_USERNAME`. O PostgreSQL recebe somente o hash. Rodar novamente preserva um administrador existente. Depois de guardar a credencial em local seguro, remova a variável de senha inicial do ambiente. Para escolher sua própria senha no primeiro acesso, use o configurador interativo em vez desse comando.

## Importar empresas e configurações do integrador

Em **Integrador → SQLite do integrador**, entre com um administrador local e clique em **Importar empresas e configurações**. O botão faz uma importação explícita de todas as empresas cadastradas na origem, incluindo as inativas:

- Empresas, conta/token FLW e regras de tabulação automática.
- Adapters CRM, configurações e segredos, com proteção criptográfica no PostgreSQL.
- Mapeamentos de tabulação e campos personalizados.
- Snapshot criptografado completo dessas configurações por empresa, incluindo configurações extras e `configuracao_flw`, quando disponíveis.

A lista regular **Empresas** e seus detalhes passam a consultar somente o PostgreSQL. A consulta ao SQLite permanece disponível separadamente pelo botão **Consultar empresas do integrador**. A configuração de IA não verifica o SQLite ao carregar os provedores; a consulta de disponibilidade ocorre ao abrir a aba de banco.

A importação usa um snapshot SQLite consistente e uma transação PostgreSQL: falhas desfazem todos os registros daquela execução. Um lock impede importações concorrentes. O SQLite continua somente leitura. O resultado mostra quantidades de empresas novas/atualizadas, CRMs, tabulações e campos; cada execução concluída fica em `integrator_imports`.

IDs externos são remapeados para IDs próprios, sem misturar empresas locais de mesmo nome/slug. A identificação reaproveita a referência da mesma origem ou a conta FLW única já cadastrada. Reimportar atualiza os campos importados e os mapeamentos de mesma classificação/chave, sem duplicar empresas. Valores locais nesses mesmos campos podem ser substituídos pela origem. Empresas e mapeamentos que só existem localmente não são apagados; a remoção de um item no SQLite não causa exclusão automática no PostgreSQL.

Usuários, senhas de login, configurações globais de IA e históricos/conversas não são importados. O acesso local fica independente do SQLite. Quem escolhe **Usuário do integrador** no login ainda depende dele para autenticação; o vínculo externo da empresa é remapeado para consultar seus cadastros locais de forma isolada.

Endpoint: `POST /api/integrator/import`, exclusivo de administrador local. O botão não inicia importações automaticamente e não dispara chamadas aos provedores de IA ou ao CRM.


## Recuperação de conversas FLW

No menu **Coleta de conversas**, escolha uma empresa ativa do PostgreSQL com token FLW, salve o limite de mensagens (1–100, padrão 10) e clique em **Recuperar conversas de hoje**. Contas importadas continuam funcionando sem o SQLite. O processo percorre páginas de 10 conversas; pode ser interrompido após a página atual e retomado na mesma tela. A cada 100 páginas, pausa para continuação explícita. Reabrir a tela inicia novamente na página 1, sem duplicar os registros.

O dia é o encerramento (`EndAt`) em `America/Sao_Paulo`, convertido em UTC para a consulta. A rotina usa `GET /chat/v2/session`, `Status=COMPLETED`, `EndAt.After/Before` e detalhes de classificação. Valida localmente a empresa quando informada, o encerramento no período e `classification` explicitamente nula. Campo de classificação ausente não é tratado como ausência de classificação.

As últimas N mensagens vêm de `GET /chat/v1/session/{id}/message`, com `OrderBy=CreatedAt`, `OrderDirection=DESCENDING` e `PageSize=N`. São persistidas em ordem cronológica. Mensagens sem texto ocupam uma posição no limite e são representadas por um marcador; transcrições já disponíveis são usadas. Não há download de anexos ou transcrição automática. `FROM_HUB` identifica mensagens do cliente; `TO_HUB`, mensagens de operador/sistema.

Cada amostra é gravada atomicamente em `conversas` e `mensagens`, criptografada e sem duplicatas. Nova coleta substitui a amostra anterior apenas depois de recuperar e validar a nova página de mensagens. Nomes conhecidos, e-mails e identificadores numéricos reconhecidos são mascarados nos textos antes de gravar; isso não equivale a anonimização completa de texto livre. Não se armazenam payloads brutos. Configuração por empresa em `flw_collection_settings` (migração 004).

Há tentativas com espera progressiva, circuito de indisponibilidade, tempo máximo por página, bloqueio de concorrência e correlação de requisições sem logs de conteúdo ou credenciais. Falha parcial preserva as conversas já salvas e permite repetir a página. As rotas `/api/companies/{id}/collection/settings`, `/today` e `/conversations` exigem administrador.

A coleta prepara os dados para classificação. A análise pode ser iniciada pelos botões de processamento ou pelo agendamento da empresa. Não há alteração automática na FLW ou no CRM. A validação automatizada utiliza respostas sintéticas; a compatibilidade com a conta FLW real deve ser confirmada pela primeira coleta manual.

Referências do mesmo serviço: [sessões](https://englobe-crm.readme.io/reference/get_v2-session) e [mensagens por sessão](https://englobe-crm.readme.io/reference/get_v1-session-id-message), além do adapter existente em `../integracao_vcom_cobmais/src/services/flw.js`.


## Classificação das conversas por IA

1. Cadastre e habilite a chave e o modelo em **Provedores de IA**.
2. Em **Classificações**, selecione a empresa e cadastre nomes e critérios das classificações. A edição permite inativar opções preservando o histórico.
3. Na aba **Instruções de IA**, escolha OpenAI ou Gemini e salve as instruções da empresa.
4. Em **Coleta de conversas**, recupere as conversas. A tabela mostra nome, telefone, operador, total de mensagens, situação e classificação. **Mostrar mensagens** abre o histórico paginado e a justificativa da IA.
5. Use **Classificar** para uma conversa ou **Processar pendentes desta página** para até 20 conversas exibidas. O lote para na primeira falha e preserva os resultados já concluídos. **Reprocessar** solicita uma nova interpretação da conversa selecionada.

A IA recebe apenas textos com dados pessoais reconhecidos mascarados, papéis de cliente/operador e opções da empresa. Nome, telefone e operador solicitados para consulta são armazenados exclusivamente em contexto criptografado e não enviados como metadados ao provedor. Textos livres podem conter informações pessoais não reconhecidas pelo mascaramento. Contas antigas devem recuperar novamente as conversas para preencher os campos de identificação ausentes. A amostra não contém o histórico completo quando o limite configurado é menor que o total de mensagens.

A resposta estruturada é validada com Pydantic e conferida contra os IDs ativos da empresa. Sem evidência suficiente, a IA retorna a opção de revisão; não se inventa uma classificação cadastrada. Falha, recusa ou resposta inválida preserva a interpretação anterior. O processamento depende de modelo com suporte a saída estruturada e pode gerar cobrança pela API. Não há troca automática de provedor.

Resultados são gravados atomicamente no PostgreSQL, com decisão, justificativa, provedor e modelo criptografados. Amostras e critérios idênticos reutilizam o resultado anterior; mudanças nas mensagens invalidam a decisão antiga. O botão explícito **Reprocessar** ignora esse cache. Coleção, processamento e edição de critérios utilizam o mesmo bloqueio por empresa. A migração 005 cria `company_ai_settings`, `conversation_classifications` e `conversation_decisions`, sem modificar o SQLite.

Os resultados concluídos aparecem também na **Tela principal**, com acesso às mensagens. Administradores executam análises e mantêm classificações; gestores e operadores consultam mensagens/resultados da própria empresa. Usuários do integrador têm seus IDs traduzidos para os cadastros nativos antes de consultar os históricos.

Referências: [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) e [Gemini Structured Outputs](https://ai.google.dev/gemini-api/docs/generate-content/structured-output). As chamadas reais aos provedores são feitas somente após a ação do usuário; a validação automatizada usa respostas simuladas.


## Contexto (content) da IA

Em **Provedores de IA → Content da IA por empresa**, escolha a empresa e preencha **Content** com a descrição do negócio e dos atendimentos. Em **Classificações → Instruções de IA**, escolha o provedor e defina critérios adicionais; basta informar content ou instruções para habilitar o processamento.

Não é necessário copiar as classificações para o content: cada análise monta o conteúdo com `content`, `classifications` (IDs, nomes e critérios ativos) e `messages`. O backend consulta todas as opções ativas da empresa. Campos pessoais reconhecidos são mascarados antes do envio.

O contexto é criptografado em `company_ai_context` (migração 006) e isolado por empresa. Alterar o contexto invalida o cache da análise. Instruções existentes permanecem preservadas; clientes antigos que não enviam `content` não apagam o contexto salvo.

## Consultar empresas no PostgreSQL do Hub Integrador

Configure `HUB_DATABASE_URL` no `.env` com uma URI no formato
`postgresql://usuario_leitura:senha@integracao-vcom-cobmais-postgres:5432/integracao`.
Use um usuário com permissão de leitura nas tabelas `empresas`, `crms` e `tabulacoes_mapeamento`.
O endereço e o nome do banco devem corresponder ao ambiente do integrador.

Com o Hub ativo e sua rede Docker criada, suba o Analise IA FLW com:

```sh
docker compose -f compose.yaml -f compose.hub.yaml up -d --build
```

Como administrador, abra **Integrador**. Busque a empresa por nome ou slug e
clique em **Consultar** para ver suas tabulações. A lista inclui empresas ativas
e inativas. Um administrador local pode usar **Cadastrar no Analise IA FLW**
para copiar a empresa selecionada e as tabulações ainda ausentes. O token FLW
é criptografado no destino e não é exibido. O Hub permanece em somente leitura.
