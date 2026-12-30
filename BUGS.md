# Bugs e pendências

Registro do que foi corrigido neste fork e do que ainda está em aberto.
Cada item diz como foi descoberto e o que falta para fechá-lo.

## Em aberto

### 1. Sinal das cotas ponto-ponto em sketches (não confirmado)

Em `create_sketch` (constraint-first), uma `DISTANCE` com
`direction: HORIZONTAL` entre **dois pontos** (por exemplo `origin` e
`d5.center`) parece manter sinal: os centros pedidos em x negativo acabaram
do lado positivo. As mesmas cotas entre **ponto e linha** funcionaram dos dois
lados.

- Como apareceu: sketch "Entalhes" do bumper recriado. Os 4 dogbones da
  ponta esquerda não foram cortados; os da direita, sim. Volume do corte
  confirmou 4 dogbones em vez de 8.
- O que não foi confirmado: `inspect_sketch` mostra as sementes enviadas, não
  a geometria resolvida, então não provou onde o solver pôs os círculos.
  Também não se sabe se `VERTICAL` tem o mesmo efeito.
- Contorno usado: posicionar pontos com cota ponto-linha (centro até uma
  aresta próxima), nunca ponto-ponto a partir da origem quando o ponto fica
  do lado negativo.
- Para fechar: um sketch de teste com um ponto em x negativo cotado a partir
  da origem, ler a geometria resolvida (render_sketch ou corpo extrudado) e,
  se o sinal for real, enviar o parâmetro de sentido certo no builder ou
  rejeitar a combinação com uma mensagem clara.

### 2. Avaliação de FeatureScript falha na leitura por versão

Com `versionId` + `linkDocumentId`, `describe_part_studio` devolve
`bbox: unknown` e `face areas: (FS probe unavailable)`. GET de peças,
features, massproperties e bodydetails funcionam.

- O cliente permite o POST `/featurescript` em modo versão e reescreve o
  caminho para `/v/`. O corpo do erro não foi lido (o describe engole a
  falha).
- `get_bounding_box` tem um fallback que exporta a peça (POST); em modo
  versão ele é bloqueado de propósito e vira erro.
- Para fechar: chamar `eval_featurescript` em modo versão e ler o corpo do
  erro; se a versão não aceitar avaliação, usar GET
  `/partstudios/.../boundingboxes` (aceita `linkDocumentId`).

### 3. Qual campo o Onshape v9 rejeita

`parameterName: ""` e `libraryRelationType: "NONE"` foram removidos juntos de
todos os builders depois do HTTP 400 `BTWeirdStringValueException`. Não se
sabe qual dos dois é o culpado.

### 4. Builders sem teste na API real

Revolve, thicken, fillet, chamfer, pattern, boolean, shell e offset_plane
receberam a correção do item 3, mas nenhum foi executado na API real.
`thicken` ainda envia `queryStatement` e `deterministicIds: []` na query de
região, os campos que foram tirados do extrude.

### 5. Tipos de restrição não validados

`MIDPOINT` e outros tipos marcados como "educated guesses" em
`sketch_constraints.py` nunca foram testados na API real.

### 6. `search_documents` e o limite de 20

`list_documents` agora pagina porque o Onshape rejeita `limit > 20`.
`search_documents` também recebe `limit` e não foi verificado.

### 7. Leitura de microversão (`/m/`)

O modo versão só cobre `/v/`. Links `/m/` ainda não têm leitura direta.

### 8. copiar_documento: casos não testados na API real

Testado de verdade só com link `/w/` de documento público. Links `/v/` (com
e sem `copiarWorkspacePrincipal`) e links sem workspace só têm testes com
mocks. O primeiro link testado deu 403 ("Resource does not exist, or you do
not have permission") e a causa não foi investigada.

### 9. Descrição do documento não editável

Não existe ferramenta para editar a descrição de um documento já criado. A
skill recriar-peca registra equipe e origem só na criação.

### 10. Schema de ferramenta em cache no cliente

Depois de reconectar o servidor, a sessão do Claude Code continuou com o
schema antigo das ferramentas (sem `versionId`, com `workspaceId`
obrigatório). O servidor estava certo; foi preciso passar
`workspaceId: "version-read"` como marcador. Não é bug do plugin, mas afeta
quem usa as ferramentas novas sem reiniciar a sessão.

### 11. Lint antigo em `server.py`

Três avisos do ruff que já existiam: dois imports sem uso
(`DEFAULT_FS_VERSION`, `get_image_meta`) e `Dict` sem import em
`create_document` (anotação local, não quebra em execução).

## Corrigido neste fork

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
