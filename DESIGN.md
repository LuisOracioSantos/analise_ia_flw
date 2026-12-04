# Design

Interface administrativa clara, para uso local e com foco em desktop, confirmada pelo usuário.
Modo Operate: tarefas prioritárias são salvar um provedor, verificar conexão e consultar os vínculos de uma empresa.
Tipografia IBM Plex Sans auto-hospedada; fundo claro neutro, verde sóbrio para ação e estado positivo, vermelho para erro.
Navegação lateral persistente no desktop. O layout para celular não é prioridade e só deve ser trabalhado mediante pedido explícito do usuário.
Formulário único com seletor de ChatGPT ou Gemini, configurações independentes por provedor, rótulos permanentes, segredo em campo de senha e confirmação explícita de remoção ou descarte de alterações.
Tabelas paginadas, busca com debounce de 350ms, estados de carregamento/vazio/erro e foco visível.
Segredos nunca aparecem como valores de resposta, máscaras parciais ou exemplos reais.
