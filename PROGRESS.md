# Progresso

Branch: `feat/roadmap-velocidade-auditoria`. Base: 745 testes passando. Final: 787 passando.

## Estado

| Id | Estado | Nota |
|----|--------|------|
| R1 | feito | refs ordenadas pelas sementes; skills corrigidas (origin é livre) |
| R2 | feito (mock) | bbox por GET boundingboxes; FS via link recusado |
| R3 | feito | reclassificado, sem investigar |
| R4 | parcial | fillet/chamfer/offset_plane OK real; thicken/pattern/revolve sem campos vazios; shell/pattern/revolve/thicken/boolean sem teste real |
| R5 | feito (solver) | ANGLE e MIDPOINT corrigidos; EQUAL círculos OK; falta conferir pelo create_sketch |
| R6 | feito | paginação de 20 |
| R7 | feito (mock) | microversionId |
| R8 | feito (docs) | passos de teste real no BUGS #8 |
| R9 | feito (mock) | editar_documento |
| R10 | feito | README |
| R11 | feito | ruff limpo em server.py |
| R12 | feito | skill modelar-peca + tests/test_skills.py |
| S1 | feito | snapshots em paralelo |
| S2 | descartado | conflita com S1: pular o massproperties de antes exige esperar o bodydetails |
| S3 | feito | GET 1 retry em 429; POST nunca |
| A1 | feito | AUDIT.md; achados 1-5 corrigidos com teste; 6 adiado de propósito |

## Requisições reais (limite 60, parar em 55)

Documento de teste: "Teste - claude-cad", doc `653b34dd9e6686ce019cf875`,
workspace `f0f1c6c70745d87a0c42edc7`, Part Studio `9e328d2f114d1cf4ecabfb21`.

| Passo | Chamada | Req. est. | Acumulado |
|-------|---------|-----------|-----------|
| A0 | create_document | 2 | 2 |
| A1 | create_sketch "A1 sinal" | 3 | 5 |
| A1 | create_extrude "A1 pinos" | 5 | 10 |
| A1 | get_bounding_box | 1 | 11 |
| A1b | create_sketch "A1b ordem invertida" | 3 | 14 |
| A1b | create_extrude "A1b pinos" | 5 | 19 |
| A2 | create_sketch "A2 tipos" | 3 | 22 |
| A2 | edit_sketch (3 passos de bissecção) | 9 | 31 |
| A3 | create_fillet | 5 | 36 |
| A3 | create_chamfer | 5 | 41 |
| A3 | create_offset_plane | 5 | 46 |
| A4 | get_bounding_box em modo versão (origem) | 1 | 47 |
| A5 | search_documents limit 30 | 1 | 48 |

A6 (describe final) pulado para ficar longe do limite.

## Resultados da Fase A

- **A1 (R1), confirmado.** `DISTANCE HORIZONTAL/VERTICAL` entre dois pontos
  tem sinal: o solver impõe `segundo − primeiro = +valor` no eixo do sketch.
  Sketch com `origin`(0,0), `c` semente (−30,0) e cota origin→c.center
  30 mm, `v` semente (0,−20) e cota origin→v.center 20 mm: os pinos ficaram
  em (−30,0) e (−60,20). O ponto `origin` andou para (−60,0). Com a ordem
  invertida (`c2.center`→`o2`), nada se moveu: (70,0) e (100,−20).
  Achado extra: o ponto `origin` do sketch é um ponto livre, não a origem do
  plano. O SKILL.md do onshape diz o contrário.
- **Achado extra (bloco `changes`).** A `bbox_after_mm` do extrude ficou
  errada: deu x −55..−25, y 0..20, contra o real de x −65..−25, y −5..25.
  As arestas circulares saem com `length_mm 0.0`.
- **A2 (R5).** OK na API real: VERTICAL (linha), PARALLEL, EQUAL (linhas),
  PERPENDICULAR, HORIZONTAL, COINCIDENT. O sketch com os 12 dava
  `SKETCH_UNSOLVABLE_CONSTRAINT`. Tirando MIDPOINT, ANGLE, EQUAL (círculos) e
  as duas cotas apelidadas, ficou OK. Readicionar MIDPOINT, ANGLE e EQUAL
  (círculos) voltou ao WARNING, e tirar só o MIDPOINT não resolveu. Logo, ANGLE
  ou EQUAL (círculos) falha; o MIDPOINT ficou indeterminado. Parei no limite
  de 3 passos. O sketch "A2 tipos" fica em WARNING no documento de teste.
- **A3 (R4).** fillet OK (−6,44 mm³), chamfer OK (−14,66 mm³), offset_plane
  OK. As duas variações de volume batem com a conta à mão. shell e
  linear_pattern não foram testados (precisam de uma caixa e de uma aresta
  reta, que custariam mais requisições).
- **A4 (R2).** POST `/featurescript` em versão vinculada (`linkDocumentId`)
  dá 403.
- **A5 (R6).** `limit=30` dá 400.

## R5: ANGLE e MIDPOINT

- Isolados pelo `create_sketch` antigo: EQUAL (círculos) OK; ANGLE e MIDPOINT
  dão `SKETCH_UNSOLVABLE_CONSTRAINT`, em qualquer ordem das referências.
- Testado com `skConstraint` em `eval_featurescript`, que não grava nada.
  ANGLE sem `aligned`/`clockwise` falha. Com eles, 16 de 16 casos OK. O ângulo
  da 1ª para a 2ª linha, para um valor v, resolve em:

  | aligned | clockwise | ângulo |
  |---------|-----------|--------|
  | true | false | v |
  | true | true | −v |
  | false | false | v − 180 |
  | false | true | 180 − v |

- MIDPOINT com `localEntity1`/`localEntity2` OK nas duas ordens, erro 0 mm.
- Os sketches de teste e o "A2 tipos" foram apagados do documento.

## Corpos de erro

- A4, `POST /api/v8/partstudios/d/a7a71ee252375bd9d39bf075/v/f003bb67fdc63bf2434195d0/e/a06906832f608cb049785124/featurescript?linkDocumentId=5350a19e7f204ec1d161cb64`:
  403 `{'message': 'Resource does not exist, or you do not have permission to access it.', 'status': 403, 'code': 0}`
- A5, `GET /api/v6/documents?q=Teste&limit=30`: 400
  `[{'message': 'must be less than or equal to 20', 'path': 'BTRestDocument.getDocuments.limit', 'invalidValue': '30'}]`
- A2: `SKETCH_UNSOLVABLE_CONSTRAINT (WARNING)` (sem corpo HTTP; é status de feature).
