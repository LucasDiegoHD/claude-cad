# Auditoria do plugin (2026-12-30)

**O que o repo faz:** é um servidor MCP em Python que deixa o Claude dirigir o
Onshape (CAD na nuvem) pela API REST: cria sketches e features, lê a geometria,
renderiza vistas e monta assemblies. Roda localmente por stdio, uma sessão por
usuário.

**Carga considerada:** uma pessoa, uma sessão do Claude Code, com rajadas de
requisições paralelas (o describe dispara 6 de uma vez) e sessões longas, com
centenas de renders.

Lido a fundo: `api/client.py`, `api/feature_apply.py`, `api/geometry_diff.py`,
`api/entities.py` (classificação de arestas), `api/documents.py`,
`api/describe.py`, `api/rendering.py` (cache) e os trechos de `server.py` com
versão, cópia, exportação e exclusão.

## Precisa corrigir

1. **Caixa envolvente errada no bloco `changes`** (`onshape_mcp/api/geometry_diff.py:143`)
   - **O que é:** depois de cada feature, o plugin mostra o que mudou,
     inclusive a caixa envolvente (o menor bloco alinhado aos eixos que contém
     a peça).
   - **Problema:** a caixa é montada só com os vértices. Um círculo fechado
     tem um único vértice, na "costura". Em dois pinos Ø10 em (−30,0) e
     (−60,20), a caixa saiu x −55..−25, y 0..20. O real é x −65..−25,
     y −5..25 (visto na API real, PROGRESS.md A1).
   - **Correção:** somar o alcance de cada aresta circular (centro ± raio no
     plano do círculo), usando `curve.origin`, `curve.direction` e
     `curve.radius`.
   - **Se não corrigir:** o Claude confere a peça por uma caixa falsa e aceita
     furos ou pinos no lugar errado.

2. **Comprimento de círculos e arcos errado** (`onshape_mcp/api/geometry_diff.py:74`, `onshape_mcp/api/entities.py:150`)
   - **O que é:** o comprimento de cada aresta, usado no `changes` e no filtro
     `lengthRangeMm` do `list_entities`.
   - **Problema:** o comprimento é a distância reta entre início e fim. Num
     círculo fechado, início = fim, então sai 0,0 mm (visto na API real). Num
     arco, sai a corda, não o arco. Um filtro `lengthRangeMm: [30, 32]` nunca
     acha a borda de um furo Ø10 (31,4 mm).
   - **Correção:** círculo fechado com raio vale 2πr. Arco com centro vale o
     raio vezes o ângulo varrido (início, meio, fim).
   - **Se não corrigir:** filtros de aresta por comprimento erram em silêncio
     para furos e cantos arredondados.

## Deveria corrigir

3. **Cache de imagens só cresce** (`onshape_mcp/api/rendering.py:52`)
   - **O que é:** cada render fica em memória (`_IMAGE_CACHE`) para o
     `crop_image` usar depois.
   - **Problema:** nada é apagado. Um describe gera 4 PNGs de centenas de KB.
     Com 200 describes numa sessão longa, passa de 100 MB e não volta.
   - **Correção:** guardar só as 200 imagens mais recentes e apagar a mais
     antiga (o `dict` já mantém a ordem de inserção).
   - **Se não corrigir:** o servidor fica pesado em sessões longas de
     modelagem.

4. **Nome do arquivo exportado não é limpo direito** (`onshape_mcp/server.py:2412`)
   - **O que é:** `export_*` grava o arquivo baixado numa pasta de exportação,
     com um nome baseado no nome que vem do Onshape.
   - **Problema:** só `/` é trocado. No Windows, `\` também separa pastas, e o
     nome pode vir de um documento público de terceiros. Um nome com `..\`
     tenta sair da pasta. Hoje o prefixo de data impede que isso funcione, mas
     só por acaso.
   - **Correção:** usar só o último trecho do nome (`os.path.basename` depois
     de trocar `\` por `/`).
   - **Se não corrigir:** a proteção depende de um detalhe do prefixo, e uma
     mudança futura pode abrir escrita fora da pasta.

## Bom ter

5. **Resultado de busca some em silêncio** (`onshape_mcp/api/documents.py:231`)
   - **O que é:** `search_documents` converte cada item da resposta.
   - **Problema:** um item com dado inesperado (por exemplo `owner: null`)
     cai num `except Exception: continue`, sem log. `list_documents` ao menos
     avisa no stderr.
   - **Correção:** usar `logger.warning` nos dois laços, como no resto do
     código.
   - **Se não corrigir:** um documento pode não aparecer na busca sem
     explicação.

6. **`server.py` com 5.500 linhas faz dois trabalhos** (`onshape_mcp/server.py`)
   - **O que é:** o arquivo tem os schemas das ~70 ferramentas e um
     `if/elif` gigante com a execução de cada uma.
   - **Problema:** para mudar uma ferramenta, é preciso editar dois pontos
     distantes do mesmo arquivo. Esquecer um deles já aconteceu (o schema
     antigo sem `versionId`).
   - **Correção:** não mexer agora. Se crescer mais, separar por grupo
     (documentos, sketch, features, assembly), cada um com schema e execução
     juntos.
   - **Se não corrigir:** o custo de manutenção sobe a cada ferramenta nova.

Veredito: a base está saudável. Corrija primeiro 1 e 2: dão medidas falsas
nas conferências que o Claude usa para decidir se uma feature ficou certa.

Lean: nenhum ganho grande. Os imports mortos já saíram no R11.

Não verificado: assemblies e mates (`analysis/`, `builders/mate.py`),
`drawing_ocr.py`, `sketch_render.py`, `custom_features.py` e os scripts em
`tools/` e `scripts/`. Também não testei carga real nem limites de
requisição do Onshape além do 429.

## Situação

- 1, 2, 3, 4: corrigidos nesta branch, cada um com teste. Os campos
  `curve.origin`/`curve.direction` não têm fixture real; falta conferir na
  API real.
- 5: corrigido, com teste.
- 6: adiado de propósito, conforme a própria correção ("não mexer agora").
