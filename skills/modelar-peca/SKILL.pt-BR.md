---
name: modelar-peca
description: Chat de modelagem. O mentor descreve uma peça em texto e indica o documento Onshape de destino; o Claude pergunta o que faltar, mostra o plano, espera aprovação, modela com features nativas e variáveis e devolve imagens e medidas. Use quando alguém descrever uma peça para modelar num documento. Não use para recriar peça a partir de um link de CAD existente (use recriar-peca) nem quando a referência for uma imagem ou desenho (use vision-decompose antes).
---

[English](SKILL.md) | **Português**

# Modelar peça — perguntar, planejar, aprovar, modelar, entregar

> **A API do Onshape está desligada.** As ferramentas deste plugin que falam com o Onshape param sem enviar nada. Não peça para ligar: use FeatureScript colado pelo usuário no navegador, com `docs/public-part-step-by-step.pt-BR.md`. O texto abaixo só vale por inteiro se uma pessoa ligar a API.

Entrada: a descrição da peça, em texto, e o documento de destino. O fluxo
tem cinco etapas e uma parada obrigatória para aprovação. Conte as
requisições à API e informe o total no fim. Carregue também a skill
`onshape`: ela tem as convenções de unidades, planos e verificação. Se a peça
é de robô FRC, carregue `contexto-equipe` e `padrao-frc` antes das perguntas e siga-as no plano.

Chapa, gusset e suporte plano saem de `generate_plate`: o desenho do plano não gasta
chamada, e a peça nasce com sketches nativos. Tubo furado e espaçador saem de `generate_tube`, do mesmo jeito. A chapa de baixo do chassi swerve sai de `generate_chassis_plate`. Placas, tubos e espaçadores que se encaixam saem juntos de `generate_set`, com o assembly. Para o resto, o caminho padrão é o **modo econômico** (seção 0 de `padrao-frc`): a peça inteira em
um `write_featurescript_feature`, com as medidas principais como campos. A
etapa 4 abaixo descreve o **modo completo**, com features nativas, usado só
quando o usuário pedir.

## Regras fixas

- **A aprovação explícita do plano de cada peça é obrigatória, mesmo em
  execução sem acompanhamento.** Sem um "aprovo" (ou equivalente claro) do
  usuário para o plano daquela peça, não chame nenhuma ferramenta de
  escrita. Uma autorização geral para "rodar sozinho" não conta como
  aprovação de peça.
- Só escreva no documento de destino. Nunca altere outro documento.
- Não apague nem compartilhe documentos. Nunca `delete_document` nem
  `isPublic`.
- Peças COTS (parafusos, porcas, rolamentos, motores, perfis de catálogo)
  não são modeladas, só listadas.
- Medidas que a equipe vai querer mudar viram variáveis numa Variable
  Studio. Não deixe número solto de projeto em sketch ou extrude. No modo
  econômico, viram campos da feature.
- Peça repetida é modelada uma vez. As cópias vão para a Assembly.
- No modo completo, uma feature por vez, com status OK antes da próxima.
- Antes da primeira chamada real à API, avise o usuário se ele pediu isso.

## 1. Entrada

- Descrição: forma, medidas, furos, material, processo de fabricação.
- Documento de destino: link ou id. Interprete o link com as regras de
  `copiar_documento` (/w/ usa esse workspace; link sem workspace usa o
  principal). Link /v/ ou /m/ não serve de destino: versões não aceitam
  escrita. Peça um link /w/.
- Sem documento: pergunte se é para criar um novo com `create_document`
  (nunca público) e com que nome.

## 2. Perguntas (uma mensagem só)

Antes de planejar, liste numa única mensagem tudo o que falta. Só pergunte o
que muda o modelo:

- medidas sem valor ou ambíguas (total ou entre centros, raio ou diâmetro);
- material e espessura;
- processo: CNC router (dogbones nos cantos internos, diâmetro da fresa),
  corte a laser, impressão 3D ou usinagem;
- furos: diâmetro, folga, passante ou cego, posição de referência;
- plano de referência e origem (onde fica o zero da peça);
- equipe responsável (para o registro na descrição).

Use valores padrão só quando o usuário disser "pode assumir", e liste cada
valor assumido no plano.

## 3. Plano e parada obrigatória

Apresente:

- Variáveis: nome, valor e o que controlam.
- Árvore de features em ordem: plano ou face, sketch (entidades e restrições
  principais), operação (extrude NEW/REMOVE, fillet, chamfer, pattern...) e
  qual variável cada medida usa.
- O que fica de fora (COTS, detalhes cosméticos) e os valores assumidos.
- Para peça FRC, os itens da seção 10 de `padrao-frc`.
- Modo e estimativa de requisições: econômico, 6 por envio; completo, 1 por
  sketch ou extrude, 6 para nomes e materiais, 5 para a conferência final.
- Nome do documento e o texto de registro da etapa 5.

Pergunte: "Aprova este plano para a peça <nome>?" e **pare**. Se o usuário
pedir mudanças, refaça o plano e pergunte de novo.

## 4. Modelagem

No modo econômico: confira as contas no computador, escreva o FeatureScript com
nome, material e origem, envie uma vez e compare `measures` com o plano. Para
corrigir, envie de novo com o mesmo `fsElementId` e `featureId`.

No modo completo:

1. Se o documento é novo: `create_document` com o nome e a descrição de
   registro. Se já existe: grave o registro com `editar_documento`
   (`descricao`), só no documento de destino.
2. `create_variable_studio` e um `set_variable` por variável. Depois, um
   `get_variables` para conferir.
3. Para cada feature do plano aprovado:
   - crie a feature;
   - confira o status OK na resposta. As medidas ficam para a conferência
     única do final; `trackChanges: true` só para achar um problema;
   - se der ERROR ou WARNING, pare e corrija a mesma feature
     (`update_feature` ou `edit_sketch`). Não empilhe features de correção.
     Com `rolled_back: true`, o sketch já foi desfeito: corrija a causa e
     chame a ferramenta de novo.
4. Sketches constraint-first, com `#variavel` nas dimensões. Pendências
   conhecidas (BUGS.md):
   - Prenda cada sketch à origem (`ext:origin`) ou a um sketch anterior
     (`ext:<featureId>/<entidade>`). Um ponto em [0,0] é livre e não ancora.
   - Cotas ponto-ponto HORIZONTAL/VERTICAL têm sinal. O builder ordena pelas
     sementes, então ponha cada semente do lado certo.
   - `ANGLE` segue as sementes: desenhe as linhas já perto do ângulo final.
     Com `#variavel`, o valor é o ângulo entre os sentidos início→fim.
   - O bloco `changes` pode trazer a bbox errada. Para medir, use
     `get_bounding_box`.
5. Se mudar de ideia no meio (uma feature do plano não funciona), pare e
   mostre o novo plano. Não modele fora do plano aprovado.

## 5. Entrega

- No modo completo, `check_part_studio`: medidas, nomes, materiais e uma imagem.
  No econômico, a resposta do envio já traz as medidas e a imagem.
- Tabela de medidas, com tolerância de 0,01 mm:

| Medida | Pedida | Obtida | Diferença |
|--------|--------|--------|-----------|

  Itens mínimos: caixa envolvente (x, y, z) por `measures`, volume,
  número e diâmetro dos furos, posição dos furos.
- Para peça FRC, o checklist da seção 11 de `padrao-frc`, item a item.
- Lista de diferenças e do que ficou de fora.
- Texto de registro gravado na descrição:

```
Modelado a partir de descrição: <resumo de uma linha>
Equipe: <equipe>
Data: <AAAA-MM-DD>
```

- Link do documento e total de requisições (escrita e conferência).
