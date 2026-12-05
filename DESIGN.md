# Design

Interface administrativa clara, para uso local e com foco em desktop, confirmada pelo usuário.
Modo Operate: tarefas prioritárias são salvar um provedor, verificar conexão e consultar os vínculos de uma empresa.
A referência visual é o Hub Integrador do repositório `integracao_vcom_cobmais`.
Use a identidade Intermedius com a marca compartilhada e a pilha de fontes do
sistema do Hub. A barra superior e o menu usam azul-marinho `#102a4c`, ações
primárias `#1a3c6e` e seleção `#1d4ed8`. O fundo é `#f4f6f9`, com painéis
brancos, linhas `#e2e8f0` e texto principal `#1e293b`. Reserve verde, âmbar e
vermelho para estados de sucesso, atenção e erro. Reutilize botões, campos,
tabelas e margens compartilhados ao criar novas telas.
Navegação lateral persistente no desktop. O layout para celular não é prioridade e só deve ser trabalhado mediante pedido explícito do usuário.
Formulário único com seletor de ChatGPT ou Gemini, configurações independentes por provedor, rótulos permanentes, segredo em campo de senha e confirmação explícita de remoção ou descarte de alterações.
Tabelas paginadas, busca com debounce de 350ms, estados de carregamento/vazio/erro e foco visível.
Segredos nunca aparecem como valores de resposta, máscaras parciais ou exemplos reais.
