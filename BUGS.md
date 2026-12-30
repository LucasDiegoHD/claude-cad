# Bugs e pendências

Registro do que foi corrigido neste fork e do que ainda está em aberto.
Cada item diz como foi descoberto e o que falta para fechá-lo.

## Em aberto

### 3. Qual campo o Onshape v9 rejeita (não será investigado)

`parameterName: ""` e `libraryRelationType: "NONE"` foram removidos juntos de
todos os builders depois do HTTP 400 `BTWeirdStringValueException`. Não se
sabe qual dos dois é o culpado. Decisão: os dois ficam removidos. Separar os
dois exige um payload cru fora das ferramentas e não muda nada no plugin.

### 4. Builders sem teste na API real

Validados na API real (PROGRESS.md, A3): fillet, chamfer e offset_plane, com
status OK e variação de volume batendo com a conta à mão. extrude e sketch já
estavam validados.

Ainda não testados: revolve, thicken, circular pattern, boolean e
shell. thicken, pattern e revolve não mandam mais `queryStatement: null`,
`deterministicIds: []` nem `queryString: ""`, o mesmo formato que deu 400 no
extrude (teste `tests/builders/test_v9_payload_fields.py`).

### 5. ANGLE e MIDPOINT: falta conferir pelo create_sketch

Os dois eram recusados com `SKETCH_UNSOLVABLE_CONSTRAINT` por erro no formato
enviado. ANGLE exige `aligned` e `clockwise`; MIDPOINT usa `localEntity1` e
`localEntity2`. O formato novo foi provado no solver do Onshape por
FeatureScript (PROGRESS.md, R5), mas ainda não por REST com o `create_sketch`
corrigido. EQUAL entre círculos sempre funcionou.

### 8. copiar_documento: casos não testados na API real

Testado de verdade só com link `/w/` de documento público. Links `/v/` (com
e sem `copiarWorkspacePrincipal`) e links sem workspace só têm testes com
mocks. O primeiro link testado deu 403 ("Resource does not exist, or you do
not have permission").

- Hipótese do 403: o documento não era público para a conta, ou não
  permitia cópia. O mesmo texto de 403 apareceu na avaliação de FS por
  `linkDocumentId`, então é a resposta genérica do Onshape para falta de
  permissão.
- Teste a fazer (cria documentos novos, por isso fica com o usuário):
  1. `copiar_documento` com um link `/v/` público e
     `copiarWorkspacePrincipal: false`. Esperado: recusa com mensagem, sem
     chamada de cópia.
  2. O mesmo link com `copiarWorkspacePrincipal: true`. Esperado: cópia do
     workspace principal.
  3. Um link sem `/w/` (só `/documents/<id>`). Esperado: cópia do workspace
     principal.
  4. Para o 403: `get_document` no documento do link. Se der 403, não é
     público para a conta.

### 12. Achados da auditoria ainda em aberto

Ver `AUDIT.md`: `server.py` com schema e execução separados (6), adiado de
propósito. Os achados 1 a 5 foram corrigidos. Na
correção 1, os campos `curve.origin`/`curve.direction` de `bodydetails` não
têm fixture real: falta conferir na API real que a bbox do `changes` bate
com `get_bounding_box`.

### 14. Ferramentas de mecanismo sem teste na API real

Testadas só com respostas simuladas: âncora de mate em furo
(`MID_AXIS_POINT`), `rotation` e `flip`, grupo, relação, `move_mates`,
`check_motion`, `check_assembly_interference` pela forma real,
`get_assembly_report`, `find_library_parts`, `create_mirror` e a inserção por
`transformedinstances`. O formato da relação e do `matevalues` segue o plugin
público `gpambrozio/onshape-mcp` (MIT), que declara tê-los conferido.

### 15. Cota anual de chamadas

O Onshape limita as chamadas por ano e responde 402 depois (2.500 nos planos
Free e EDU). Uma feature com `changes` caiu de 5 para 3 chamadas quando vem
logo depois de outra. O contador local não enxerga o que foi gasto antes dele.

### 16. Instância girada não acompanha variável de posição

`add_assembly_instances` com giro de 180 graus deixa a peça certa no valor
atual. Quando a variável move a peça no Part Studio, a instância girada anda
para o lado contrário. Visto na torre esquerda com `dist_torre` de 7 para
13 in. Nesse conjunto, furar as duas paredes da torre dispensou o giro. Quando
o giro for necessário, precisa de mate (item 14).

## Corrigido neste fork

- `check_motion` e `move_mates` não moviam mate ligado por relação a outro com
  limite. Agora desligam o limite de toda a cadeia e conferem cada um.
- ID de mate ou de instância com `/` dava 404 ao atualizar ou apagar.

- Mate em face de furo dava ERROR e deixava conectores soltos na árvore.
  Agora tenta o eixo da face e apaga o que sobrou quando falha.
- `check_assembly_interference` usava caixas, ignorava submontagem e pulava
  sem avisar peça de outro documento. Agora compara os sólidos.
- `test_variable` não usa mais FeatureScript, que tem limite baixo.

- `create_linear_pattern` e `create_circular_pattern` mandavam parâmetros que
  o Onshape não tem (`entities`, `directionQuery`, `axisQuery`). Agora usam
  `instanceFunction`, `directionOne` e `axis`, os nomes da biblioteca padrão.
  O linear foi conferido na API real (grade de 47 furos, direção por `ext:`).
  O circular pede `axisEntityId` e falta conferir.
- Limite de requisições (429): o erro mostra o prazo que o Onshape pede. Um
  sketch em plano deslocado não gasta mais chamada de FeatureScript, e
  `describe_part_studio` gasta uma em vez de três. Conferido na API real: o
  Onshape pediu 33372 s (cerca de 9 h) e as outras ferramentas continuaram.
- `inspect_sketch` e `render_sketch` mostravam as coordenadas de criação (item
  13). Agora leem a geometria resolvida por FeatureScript e dizem quando só
  têm as sementes. Conferido na API real.
- `set_variables`: se a leitura das variáveis falhasse, gravava só a nova e
  apagava as outras. Agora para com erro. Também mantém a descrição que já
  existia quando a chamada não traz uma.

- Ligação entre sketches: `create_sketch` e `edit_sketch` aceitam
  `ext:origin` e `ext:<featureId>/<entidade>`. Testado na API real: com o
  frame de 26 in para 30 in, o segundo sketch andou os mesmos 50,8 mm, e
  voltou depois de reeditado. Pela API passaram COINCIDENT, DISTANCE,
  MIDPOINT, PARALLEL, PERPENDICULAR e TANGENT; CONCENTRIC e EQUAL externos só
  foram provados no solver. ANGLE e OFFSET externos são recusados.
- `SKETCH_NO_PLANE` ao passar o `feature_id` de um plano offset como `faceId`
  (ou `referenceFaceId`): o servidor mandava o id da feature como se fosse id
  de face. Agora `_resolve_face_id` traduz por FeatureScript. Testado na
  API real.

- Lint antigo em `server.py` (antigo item 11): imports sem uso removidos e
  `Dict` importado. `ruff check onshape_mcp/server.py` limpo.

- Schema em cache no cliente (antigo item 10): não é bug do plugin.
  Documentado no README (seção Development): `/mcp` e, se preciso,
  reiniciar a sessão.

- Descrição não editável (antigo item 9): nova ferramenta `editar_documento`
  (`POST /api/v10/documents/{did}`, operationId updateDocumentAttributes,
  confirmado na documentação do Onshape). Manda só `name`/`description`
  dados; sem campos, recusa sem chamar a API. Falta o teste real.

- Leitura de microversão (antigo item 7): as 6 ferramentas de leitura
  aceitam `microversionId` (exclusivo com `versionId`) e leem `/m/`, com
  escrita bloqueada. Só testado com mocks; falta conferir na API real se o
  Onshape aceita `linkDocumentId` com `/m/`.

- `search_documents` e o limite de 20 (antigo item 6): `limit=30` dá 400
  (PROGRESS.md, A5). Agora pagina de 20 em 20, com o mesmo laço de
  `list_documents`.

- Bbox na leitura por versão (antigo item 2): o POST `/featurescript` por
  `linkDocumentId` dá 403 (PROGRESS.md, A4). Em modo versão, a bbox agora
  vem de GET `/partstudios/.../boundingboxes`. O POST de FS por link é
  recusado no cliente, sem gastar requisição. As áreas de face do describe
  continuam indisponíveis nesse modo. Falta conferir na API real depois do
  `/mcp`.

- Sinal das cotas ponto-ponto (antigo item 1): confirmado na API real
  (PROGRESS.md, A1/A1b). `DISTANCE HORIZONTAL/VERTICAL` entre dois pontos
  vale `segundo − primeiro = +valor`. O serializer agora troca a ordem das
  referências quando as sementes dão diferença negativa, em `create_sketch`
  e `edit_sketch`. Sementes de início e fim de arco não são lidas (a ordem
  fica como veio). Achado junto: o ponto `origin` do sketch é livre, e a
  skill onshape dizia que era fixo.

- Corpo das respostas de erro: registrado em log e anexado à mensagem de
  todas as ferramentas, com chaves e cabeçalho de autenticação removidos.
  Antes, 22 mensagens diziam só "API returned 400".
- `list_documents`: pagina de 20 em 20 (o Onshape rejeita `limit > 20`; não
  era o filtro "all").
- HTTP 400 `BTWeirdStringValueException` em extrude e sketches com
  restrições: campos removidos dos builders (ver item 3).
- `edit_sketch`: a cascata ignorava restrições sem id, que é como o
  `create_sketch` as grava, e deixava referências penduradas
  (`SKETCH_MISSING_LOCAL_REFERENCE`). Agora casa por posição e também limpa
  referências a entidades que já não existem.
- `get_assembly`: mostra `Document ID` e `Document Version` de cada
  instância, necessários para achar peças vindas de outros documentos.
- Novo: `copiar_documento` (cópia privada de documento público).
- Novo: leitura por versão com `versionId` + `linkDocumentId` em
  `get_parts`, `get_features`, `get_mass_properties`, `get_bounding_box`,
  `get_body_details` e `describe_part_studio`, com escrita bloqueada no
  cliente.
- Nova skill: `recriar-peca`.
