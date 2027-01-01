[English](public-part-step-by-step.md) | **Português**

# Usar uma peça de um CAD público, sem programar

Você copia a peça, tira uma descrição em texto, pede a mudança no chat e cola a versão da equipe no Onshape. Tudo é feito no navegador e não gasta a cota da API.

Os botões do Onshape aparecem em inglês, em **negrito**. Se algum nome estiver diferente na sua tela, mande uma captura no chat.

## Jeito mais fácil: a página

Para placas planas e tubos retos, abra o arquivo `pagina/copiar-peca.html` com dois cliques. Ela funciona no navegador, sem instalar nada, e não envia dados. Primeiro copie o documento (etapa 1 abaixo). Depois, a página guia o resto: confere o texto, desenha a peça, deixa mudar as medidas, entrega o código e compara a peça pronta com o plano.

Se a página não conseguir refazer a peça, ela prepara um pedido para o Claude Code. As etapas abaixo servem para esse caso.

## 1. Copiar o documento

1. Abra o link do CAD público e entre na sua conta.
2. Procure uma aba chamada `LICENSE`. Se existir, leia antes de continuar: ela pode limitar o uso.
3. Clique em **Make a copy to edit**. Se esse botão não aparecer, abra o menu de três linhas, no canto superior esquerdo, e escolha **Copy workspace**.
4. Dê um nome à cópia e deixe como privada. Para conferir, abra **Share**: "All Onshape users" não pode estar na lista.
5. Guarde o link do documento original e o número da equipe.

## 2. Descrever a peça

1. Na sua cópia, clique no **+** do canto inferior esquerdo e escolha **Create Feature Studio**.
2. Apague todo o texto que vier na aba nova.
3. Copie todo o conteúdo do arquivo `docs/fs-cookbook/descrever-peca.fs`, cole na aba e clique em **Commit**. Se aparecer erro em vermelho, copie o erro e mande no chat.
4. Abra a aba do Part Studio onde está a peça.
5. No fim da barra de ferramentas, abra a setinha do menu de features personalizadas. **Descrever peca** aparece em **Custom features in this workspace**. Não use **Add custom features**: esse botão busca em outros documentos e pede para criar uma versão.
6. Clique na peça. Preencha o nome, a equipe e o link. Confirme no ✓.
7. Abra o painel de avisos do FeatureScript, no ícone `{✓}` do lado direito.
8. Copie da linha `001| PECA` até a linha `FIM`. Se o texto aparecer repetido, copie só a última vez.
9. Cole no chat e diga o que quer mudar.

### Se o documento só tiver Assembly

Features personalizadas só funcionam em Part Studio. Leve uma cópia da peça para um:

1. Abra a aba do Assembly e escolha **Create Part Studio in context**. Como origem, use a origem do Assembly.
2. No Part Studio novo, abra **Transform**, escolha **Copy in place** e clique na peça. Confirme no ✓.
3. Use **Descrever peca** nessa cópia, a partir do passo 5 acima. O Feature Studio precisa estar no mesmo documento.

### Se algo não aparecer

O texto não aparece na peça nem na janela da feature, só no painel `{✓}` do Part Studio. Se o painel estiver vazio, deixe-o aberto, clique duas vezes na feature e confirme no ✓ de novo.

A feature não altera a peça. Se quiser, apague-a da lista depois de copiar o texto.

Se **Descrever peca** não aparecer, confira três coisas:

- O Feature Studio e o Part Studio estão no **mesmo documento**.
- Você clicou em **Commit** depois de colar.
- O ícone `{✓}` do Feature Studio não está vermelho. Se estiver, clique nele e mande a mensagem no chat.

### O que o texto não conta

- Nome e material da peça: o Onshape não deixa uma feature ler esses dados. Olhe na peça original e informe no chat.
- Tolerâncias, ajuste de rolamento, acabamento e rosca. Um furo roscado pode parecer liso.
- Sketches, variáveis e o motivo de cada medida.
- Cargas, resistência e o que encosta na peça no conjunto.
- Medidas exatas de curvas e superfícies livres. O texto avisa quando elas existem.

## 3. Criar a versão da equipe

Antes desta etapa, o chat mostra o plano da peça e espera a sua aprovação.

1. Crie um documento novo no Onshape, privado.
2. Crie um Feature Studio, cole o arquivo da peça nova e clique em **Commit**, como na etapa 2.
3. No Part Studio do mesmo documento, abra o menu de features personalizadas, escolha a feature da peça e confirme no ✓.
4. Repita a etapa 2 na peça nova e cole o texto no chat, para a conferência.

## 4. Mudar uma medida

1. Na lista de features, clique duas vezes na feature da peça.
2. Troque o número e confirme no ✓.
3. Para usar uma variável do Variable Studio, insira o Variable Studio no Part Studio, acima da feature da peça. Depois digite `#` e o nome da variável no campo, por exemplo `#espessura`.
