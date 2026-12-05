# Instruções para agentes do projeto

Estas instruções se aplicam à raiz deste projeto e a todos os seus subdiretórios.

Antes de gerar, refatorar ou analisar código, leia integralmente o arquivo
[Fullstack.md](Fullstack.md), localizado nesta mesma pasta, e siga os padrões
nele definidos para a tarefa em execução.

O `Fullstack.md` é a fonte dos padrões de engenharia deste projeto. Consulte-o
também ao revisar alterações e validar a implementação.

## Prioridade da interface

A aplicação é uma interface administrativa para uso em desktop. Em tarefas de
UI, projete, ajuste e faça a revisão visual para desktop. Não crie adaptações
para celular, não amplie o escopo com testes ou capturas de tela móveis e não
apresente a versão móvel como critério de conclusão, a menos que o usuário
solicite isso explicitamente. Preserve as regras móveis já existentes quando
não forem parte da mudança; o foco padrão é a experiência no desktop.

### Identidade visual do painel

Siga a identidade visual do Hub Integrador (`integracao_vcom_cobmais`) descrita
em [DESIGN.md](DESIGN.md). Use os estilos compartilhados do frontend para
navegação, botões, formulários, tabelas e estados.

### Largura e alinhamento do painel

Use a tela **Coleta de conversas** como referência para a largura, as margens
laterais e o alinhamento do conteúdo no desktop. Todas as telas autenticadas
devem usar o mesmo contêiner de conteúdo. Quadros de largura inteira, tabelas e
formulários principais devem alinhar suas bordas às da área de conteúdo da
Coleta. Reutilize o contêiner e os estilos compartilhados. Limite a largura dos
campos quando isso facilitar a leitura, preservando a largura do quadro. Antes
de concluir uma alteração de layout, compare o resultado com a Coleta na mesma
largura de janela.
