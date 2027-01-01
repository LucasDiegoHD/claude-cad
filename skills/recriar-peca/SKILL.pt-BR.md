---
name: recriar-peca
description: Recriar uma peça de um CAD público do Onshape como peça nova, com features nativas e variáveis controladas pela equipe. Use quando o usuário passar um link de documento Onshape e o nome de uma peça e pedir para recriá-la, remodelá-la ou "refazer do zero". Não use para apenas copiar um documento (use copiar_documento).
---

[English](SKILL.md) | **Português**

# Recriar peça — ler, propor, aprovar, modelar, comparar

> **A API do Onshape está desligada.** As ferramentas deste plugin que falam com o Onshape param sem enviar nada. Não peça para ligar: use FeatureScript colado pelo usuário no navegador, com `docs/public-part-step-by-step.pt-BR.md`. O texto abaixo só vale por inteiro se uma pessoa ligar a API.

Entrada: link do documento de origem e nome da peça. O fluxo tem seis etapas
e uma parada obrigatória para aprovação. Conte as chamadas de API e informe o
total no fim. Se a peça é de robô FRC, carregue também `padrao-frc`: a
geometria segue a original, a organização da árvore segue o padrão.

## Regras fixas

- A origem é somente leitura. Nunca chame ferramentas que alterem o documento
  de origem (create_*, update_feature, delete_*, set_variable, edit_sketch,
  write_featurescript_feature) com o documentId dele. Só get_*, list_*,
  describe_part_studio, render_*, measure, get_mass_properties,
  get_bounding_box, eval_featurescript (somente leitura) e crop_image.
- Peças COTS não são remodeladas, só listadas. Exemplos: parafusos, porcas,
  arruelas, rolamentos, motores, engrenagens e polias de catálogo, perfis e
  peças de fornecedores (goBILDA, REV, AndyMark, VEX, McMaster, Misumi).
  Sinais: nome com código de catálogo ou fornecedor, peça vinda de outro
  documento (derived/linked) ou importada (STEP/Parasolid) sem árvore própria.
  Na dúvida, pergunte.
- Peça repetida é modelada uma vez. As cópias vão para a Assembly.
- Uma feature por vez. Depois de cada uma, confira com describe_part_studio
  (ou com `trackChanges: true` na própria chamada) antes da próxima.
- Medidas que a equipe vai querer mudar viram variáveis numa Variable Studio.
  Não deixe número solto em sketch ou extrude quando ele for uma medida de
  projeto.
- Antes da primeira chamada real à API, avise o usuário se ele pediu isso.

## 1. Entrada

Interprete o link com as mesmas regras de copiar_documento: /w/ usa esse
workspace; link sem workspace usa o principal. Link /v/: passe o id da versão
como `versionId` nas ferramentas de leitura (veja a etapa 2). Link /m/: passe
o id como `microversionId` nas mesmas ferramentas.

## 2. Ler a original (sem alterar)

Gaste o mínimo de chamadas. Ordem sugerida:

1. get_elements (ou find_part_studios) no workspace de origem para achar o
   Part Studio que contém a peça. Se o link tem /e/, comece por esse elemento.
2. get_parts no Part Studio: confirme que a peça pedida existe e anote o
   partId. Liste as outras peças e marque as COTS.
3. describe_part_studio com `includeFaces: true` no Part Studio: árvore de features com status, faces
   (planos, cilindros com raio), caixa envolvente, volume e imagens.
4. get_features só se precisar dos parâmetros das features (profundidades,
   expressões, variáveis da origem).

Peças vindas de outro documento (o link aponta para uma Assembly): use
get_assembly no documento público. Cada instância mostra `Document ID` e
`Document Version` da origem. Esse documento costuma ser privado (GET direto
dá 403), mas pode ser lido pela versão através do documento público: passe
`documentId` = Document ID da instância, `versionId` = Document Version e
`linkDocumentId` = id do documento público, sem `workspaceId`, nas
ferramentas get_parts, get_features, get_mass_properties, get_bounding_box,
get_body_details e describe_part_studio. Nesse modo o cliente recusa
qualquer escrita.

Se o Part Studio tem várias peças, separe as faces e medidas da peça pedida.
A caixa envolvente e o volume do describe são do Part Studio inteiro; use
get_bounding_box e get_mass_properties da peça quando houver mais de uma.

## 3. Propor a árvore e parar

Apresente ao usuário, antes de qualquer escrita:

- Peça escolhida, Part Studio e partId de origem.
- Medidas lidas: caixa envolvente, volume, furos (diâmetro, posição,
  passante ou cego), espessuras.
- Variáveis propostas (nome, valor, o que controlam).
- Árvore de features proposta, em ordem: plano ou face, sketch (entidades e
  restrições principais), operação (extrude NEW/REMOVE, fillet, chamfer,
  pattern...), e qual variável cada medida usa.
- Lista de peças COTS encontradas (não serão modeladas).
- Diferenças já previstas (por exemplo, a origem usa uma feature que o plugin
  não tem e será feita de outra forma).
- Para peça FRC, onde a original foge de `padrao-frc`. Pergunte se é para
  manter ou corrigir.
- Estimativa de chamadas de API para a modelagem.
- Nome do documento novo e o texto de registro (etapa 6).

Pergunte quem é a equipe responsável se não souber. Espere a aprovação
explícita. Não modele nada sem ela.

## 4. Modelar no documento da equipe

1. create_document com o nome aprovado e a descrição de registro (etapa 6).
   Nunca isPublic.
2. create_variable_studio e set_variable para cada variável. Depois,
   get_variables uma vez para conferir que todas existem.
3. Para cada feature da árvore aprovada, nesta ordem:
   - crie a feature;
   - confira status OK e o efeito esperado (corpos, faces novas, volume);
   - se der ERROR ou WARNING, pare, diagnostique e corrija a mesma feature
     antes de seguir. Não empilhe features de correção. Com
     `rolled_back: true`, o sketch já foi desfeito: corrija a causa e chame
     a ferramenta de novo.
4. Prefira sketches com restrições (constraint-first), ancorados na origem,
   com dimensões como `#variavel`. Furos podem sair no mesmo sketch do
   contorno: o extrude NEW deixa os laços internos vazados.

## 5. Comparar com a original

Compare a peça nova com a original e liste as diferenças em tabela:

| Item | Original | Nova | Diferença |
|------|----------|------|-----------|

Itens mínimos: caixa envolvente (x, y, z), volume, número e diâmetro dos
furos, posição dos furos, número de faces por tipo. Mostre uma imagem iso das
duas (describe_part_studio com views=["iso"]). Tolerância padrão: 0,01 mm nas
medidas e 0,1 % no volume. Diga o que ficou de fora de propósito (COTS,
detalhes cosméticos) separado do que diverge sem querer. Para peça FRC, mostre
também o checklist da seção 11 de `padrao-frc`.

## 6. Registro

A descrição do documento novo deve conter:

```
Recriado a partir de: <link de origem>
Peça de origem: <nome da peça> (partId <id>)
Equipe: <equipe>
Data: <AAAA-MM-DD>
```

Se o documento já existir sem descrição, grave-a com `editar_documento`
(`documentId` + `descricao`), só no documento da equipe, nunca na origem.

## Pendências conhecidas (ver BUGS.md)

- Cotas ponto-ponto HORIZONTAL/VERTICAL têm sinal no Onshape (confirmado
  na API real): o solver impõe `segundo − primeiro = +valor`. O builder
  agora ordena as duas referências pelas sementes, então ponha a semente do
  lado certo. Um ponto em [0,0] é livre e não ancora: prenda o sketch com
  `ext:origin` ou `ext:<featureId>/<entidade>`. Depois de cada extrude, confira a contagem
  de cilindros e o volume dos dois lados.
- Leitura por versão com `linkDocumentId`: FeatureScript não roda (403). A
  caixa envolvente vem de GET `boundingboxes` (get_bounding_box e
  describe). As áreas de face não aparecem.
- Link `/m/` com `microversionId`: testado só com mocks. Se der 403 com
  `linkDocumentId`, avise e leia o workspace principal.
- `edit_sketch`: restrições criadas pelo `create_sketch` não têm id. Para
  trocar uma entidade, remova-a por id (a cascata leva as restrições dela) e
  adicione de novo com ids novos. Se sobrar referência pendurada
  (`SKETCH_MISSING_LOCAL_REFERENCE`), passe o id que sumiu em `removeIds`.
- `editar_documento` (descrição depois da criação): testado só com mocks.
  Confira o texto no Onshape na primeira vez.
- Tipos de restrição: `VERTICAL`, `PARALLEL`, `PERPENDICULAR` e `EQUAL`
  entre linhas ou círculos foram confirmados na API real. `ANGLE` e
  `MIDPOINT` foram corrigidos e provados só no solver: confira o resultado
  na primeira vez. `ANGLE` segue as sementes; com `#variavel`, o valor é o
  ângulo entre os sentidos início→fim.
- Fillet, chamfer e offset_plane foram validados na API real. Pattern,
  revolve, thicken, shell e boolean ainda não: na primeira vez, confira o
  resultado com mais cuidado.
- A bbox e os comprimentos de círculos no bloco `changes` foram corrigidos,
  mas só com mocks. Para medir de verdade, use `get_bounding_box`.

## Relatório final

- Link do documento novo.
- Tabela de diferenças da etapa 5.
- Peças COTS listadas.
- Total de chamadas de API, separado em leitura da origem, escrita e
  conferência.
