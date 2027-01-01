---
name: onshape
description: Protocolos para usar o CAD do Onshape pelo plugin onshape-mcp. Fluxos de conferir pela imagem e pela entidade, convenções de unidade e coordenada, disciplina de iteração, quando usar FeatureScript e as armadilhas (inversão automática do corte em face, Variable Studio como elemento separado, remapeamento de ids). Carregue antes de construir qualquer coisa no Onshape.
---

[English](SKILL.md) | **Português**

# Jarvis Onshape MCP — guia do Claude

> **A API do Onshape está desligada.** As ferramentas que falam com o Onshape param sem enviar nada. Não peça para ligar: escreva FeatureScript que o usuário cola no navegador, veja `docs/public-part-step-by-step.pt-BR.md`. Os protocolos abaixo só valem se uma pessoa ligar a API.

Carregado como contexto em toda sessão do Claude que usa o plugin Jarvis Onshape MCP.
Reúne os protocolos que impedem o CAD de falhar em silêncio. Curto e direto.

## Pense em voz alta

Antes de toda chamada que não seja trivial (sketch, extrude, boolean, fillet,
chamfer, describe, export), escreva um plano curto (1 a 3 frases, em texto
comum) dizendo **POR QUE** faz a chamada e **O QUE espera ver ou
construir**. Exemplo antes de um extrude:

> *"Vou extrudar o retângulo da base 30 mm para cima. Espero uma placa plana com
> os quatro arcos de canto intactos, caixa (500, 780, 30)."*

Depois de cada resultado, diga também em 1 ou 2 frases **o que aconteceu de
fato**, principalmente se foi uma surpresa. Se o describe_part_studio mostrar
uma feature no Z errado, diga isso antes de decidir como corrigir.

Não deixe que só o JSON das chamadas apareça. Quem acompanha usa essas linhas
para achar erros no seu raciocínio.

## Unidades

A API do Onshape trabalha em metros. Há duas formas seguras de passar comprimentos:

- **Texto com a unidade**: `"30 mm"`, `"0.5 in"`, `"15 deg"`. Nunca é ambíguo; prefira esta forma.
- **Número puro**: vale como milímetros (norma do CAD na indústria). `60` é 60 mm.

**Nunca suponha polegadas** ao ler o esquema de uma ferramenta, mesmo que a descrição antiga diga "in inches". Os builders vieram de um código que usava polegadas; hoje o número puro é mm. Se a resposta mostrar tamanhos estranhos, desconfie primeiro da unidade.

Isso vale também na montagem: translações de `transform_instance`, x/y/z de `set_instance_position` e todo deslocamento de `create_*_mate` e `create_mate_connector` aceitam número puro em mm ou texto com unidade. `minLimit`/`maxLimit` de mate slider e cilíndrico são comprimentos (mm por padrão). `minLimit`/`maxLimit` de revolute são ÂNGULOS em graus (float). `get_assembly_positions` devolve mm no texto.

## Sistemas de coordenadas

- **Plano Top** = XY, normal +Z. `corner1: [0, 0]` num sketch do plano Top fica na origem do mundo.
- **Plano Front** = XZ, normal **-Y**. Note o sinal trocado (armadilha clássica).
- **Plano Right** = YZ, normal +X.

Ao desenhar numa face escolhida (`faceId` de `list_entities`), os eixos do sketch são os do sistema de coordenadas da própria face. A geometria é lida no plano da face, não no espaço do mundo.

Numa face inclinada, conferido no Onshape em 2026-12-31:
- O ponto (0, 0) do sketch é a origem do mundo projetada na face, não o centro da face. Ponha a semente de cada ponto do lado certo dele: uma distância com sinal até `ext:origin` mantém o lado da semente, e uma semente errada espelha o furo sem dar erro.
- `regionPoints` precisam estar no plano com erro menor que 0.001 mm, ou o extrude falha com `EXTRUDE_NO_SELECTED_REGION`. Calcule-os pela origem e pela normal que `evPlane` devolve, não por coordenadas arredondadas.
- Com círculos concêntricos, um extrude sem `regionPoints` pega só o anel. O corte então deixa um miolo solto e muda o id da peça. Dê um ponto no anel e outro no círculo de dentro.

## Conferir pela imagem

Depois de toda feature que cria ou muda geometria visível:

1. Chame `describe_part_studio` (não as `render_` separadas: ele traz texto estruturado e imagens de uma vez).
2. **Confira primeiro o texto**: a feature nova está na `FEATURE TREE` com status `OK`/`INFO`? As faces e arestas esperadas estão em `BODIES`? O `MASS PROPERTIES: volume` bate com o previsto?
3. Se o texto estiver certo, olhe a vista iso e procure algo estranho (assimetria, material faltando, sentido invertido).
4. Na dúvida, use `crop_image` na área. `[x1,y1,x2,y2]` normalizado em `[0,1]`.

O texto pega erros de conta e de contagem (meu ponto fraco). A imagem pega erros de orientação e de topologia. Nenhum dos dois basta sozinho.

## Sketches: por coordenadas ou por restrições

`create_sketch` tem dois modos. O certo depende do que você
modela.

### Por coordenadas (sketch simples, 1-3 primitivas)

Passe as entidades sem `id` e sem `constraints`. As posições são as que
você digitar.

```json
{
  "entities": [
    {"type": "circle", "center": [0, 0], "radius": "25 mm"},
    {"type": "circle", "center": [100, 0], "radius": "12 mm"}
  ]
}
```

É rápido. Use em placa de fixação, furo único e retângulo óbvio. Não
use quando o desenho pede tangências, concentricidades ou
cadeias de cotas: o solver resolve isso com facilidade, e coordenadas
calculadas à mão não fecham direito.

### Por restrições (transcrição de desenho)

Dê um `id` a cada entidade e liste as `constraints`. O solver do
Onshape calcula as posições a partir delas.

```json
{
  "entities": [
    {"id": "hub",   "type": "circle", "center": [0, 0],   "radius": "25 mm"},
    {"id": "tip",   "type": "circle", "center": [100, 0], "radius": "12 mm"},
    {"id": "upper", "type": "line",   "start": [0, 25], "end": [100, 12]}
  ],
  "constraints": [
    {"type": "DIAMETER", "entity": "hub", "value": "50 mm"},
    {"type": "DIAMETER", "entity": "tip", "value": "24 mm"},
    {"type": "DISTANCE", "entities": ["hub.center", "tip.center"], "value": "100 mm", "direction": "HORIZONTAL"},
    {"type": "COINCIDENT", "entities": ["upper.start", "hub"]},
    {"type": "COINCIDENT", "entities": ["upper.end", "tip"]},
    {"type": "TANGENT", "entities": ["upper", "hub"]},
    {"type": "TANGENT", "entities": ["upper", "tip"]}
  ]
}
```

As referências são ids, com subponto opcional: `line.start`,
`line.end`, `circle.center`, `arc.center`. As posições iniciais (centro e
raio em círculos e arcos; início e fim de linhas são opcionais) são só
o palpite de partida do solver: quem define a geometria final são as restrições.

### 14 tipos de restrição

Só com entidade (sem valor): `HORIZONTAL`, `VERTICAL` (só linhas),
`COINCIDENT`, `TANGENT`, `CONCENTRIC`, `PARALLEL`, `PERPENDICULAR`,
`EQUAL`, `MIDPOINT`.

Com cota (exigem `value`): `DIAMETER`, `RADIUS`,
`DISTANCE` (com `direction`: `MINIMUM | HORIZONTAL | VERTICAL`; de um
ponto a uma linha, ponha sempre `side`: `LEFT | RIGHT` da linha vista do
início para o fim, ou o ponto pode trocar de lado quando uma variável mudar),
`ANGLE` (valor em graus por padrão; `"90 deg"` / `"1.57 rad"` para outras unidades).
`ANGLE` mantém o lado em que as sementes estão: desenhe as linhas perto do ângulo
final. Com `#variable`, o valor é o ângulo entre os dois sentidos
início→fim.

Par: `OFFSET` (entidade deslocada ↔ mestra; junte uma restrição `DISTANCE`
nas mesmas duas entidades para o tamanho do deslocamento).

Apelidos: `HORIZONTAL_DISTANCE` → `DISTANCE(direction=HORIZONTAL)`,
`VERTICAL_DISTANCE` → `DISTANCE(direction=VERTICAL)`, `LENGTH` →
`DISTANCE(direction=MINIMUM)` (comprimento de linha ou de ponta a ponta de um rasgo).
`POINT_ON` é recusado: use `COINCIDENT` com um subponto.

### Mudar uma cota de um sketch que já existe

Não remova e adicione a entidade de novo: a geometria ganha outra identidade, e
as instâncias da peça na Assembly podem ficar vazias. Rode `inspect_sketch`, pegue
a posição da restrição (`#12`) e mande `removeIds: ["#12"]` com a restrição
nova em `addConstraints`, numa só chamada de `edit_sketch`. Depois prove a peça
com `test_variable`.

### Ligar à origem e a outros sketches

Uma das referências de uma restrição de par pode apontar para fora do sketch:

- `ext:origin`: a origem do Part Studio.
- `ext:<sketchFeatureId>/<entityId>`: linha, círculo, arco ou ponto de um
  sketch ANTERIOR, com `.start`, `.end` ou `.center` opcional. Os ids vêm
  de `create_sketch` ou `inspect_sketch`.

```json
{
  "entities": [
    {"id": "hub", "type": "circle", "center": [0, 0], "radius": "25 mm"}
  ],
  "constraints": [
    {"type": "COINCIDENT", "entities": ["hub.center", "ext:origin"]},
    {"type": "DIAMETER",   "entity": "hub", "value": "50 mm"}
  ]
}
```

A ligação é viva: quando o outro sketch se move, este acompanha. Funciona
com COINCIDENT, CONCENTRIC, TANGENT, PARALLEL, PERPENDICULAR, EQUAL,
MIDPOINT e DISTANCE. ANGLE e OFFSET recusam: prenda uma linha de construção à
geometria externa e use essa linha.

Sketch sem nenhuma referência `ext:` não está ancorado. Um ponto em `[0, 0]` é
livre: num teste real, o solver moveu um deles 60 mm.

**Distâncias HORIZONTAL/VERTICAL de ponto a ponto têm sinal** no envio
(o Onshape resolve `second - first = +value` no eixo). O builder agora
ordena as duas referências pelas sementes: ponha os pontos do lado que você quer.
Ele não tem semente para ponto de outro sketch: nesse caso, liste primeiro o ponto
de menor coordenada.

### Armadilhas

- **HORIZONTAL/VERTICAL só funcionam em LINHA.** Num PONTO
  (como `hub.center`), use `DISTANCE(direction=VERTICAL, value="0 mm")`
  para prender ao eixo horizontal.
- **Círculo e arco exigem semente.** O solver do Onshape precisa de um
  palpite inicial, mesmo que DIAMETER/RADIUS definam o valor final.
- **O arco vai pelo caminho curto.** O `arc` aceita `start_angle`
  e `end_angle` (graus por padrão; texto `"38 deg"` / `"1.5 rad"`
  para dizer a unidade). Se o giro anti-horário do início ao fim passar de
  180°, o builder troca as pontas sem avisar, para o arco ir pelo
  caminho curto, como o arco de três pontos da tela do Onshape. Quer
  o caminho longo? Passe `"short_arc": false` no arco.
- **Os ids são únicos no sketch.** Id repetido dá erro.
- **Subpontos não são validados.** `circle.start` não faz sentido,
  mas o builder não percebe; o Onshape recusa na hora de resolver.
- **Restrição demais aparece como `SKETCH_SOLVE_FAILED` /
  `SKETCH_UNSOLVABLE_CONSTRAINT` WARNING.** A API REST do Onshape NÃO
  diz qual restrição falhou: é um limite da
  plataforma. O plugin desfaz a chamada que falhou (`rolled_back: true`):
  sketch novo é apagado, sketch editado volta à versão
  anterior. Para recuperar: crie o sketch com poucas restrições e
  adicione o resto em grupos pequenos com `edit_sketch`. O grupo que falhar
  contém a culpada. Culpadas comuns:
  pares que se excluem (PARALLEL + PERPENDICULAR nas mesmas
  duas linhas), restrições de posição repetidas (cadeia de COINCIDENT
  que define as pontas mais de uma vez) ou tangência que força
  um arco a uma forma impossível.

### Iterar com edit_sketch

Não apague e refaça um sketch. `edit_sketch` recebe um
`sketchFeatureId` e `addEntities` / `addConstraints` / `removeIds`
e encaixa as mudanças.

```json
edit_sketch({
  "sketchFeatureId": "Fabc_0",
  "addEntities": [{"id": "bore", "type": "circle", "center": [0,0], "radius": "18 mm"}],
  "addConstraints": [
    {"id": "d_bore", "type": "DIAMETER", "entity": "bore", "value": "36 mm"},
    {"id": "c_bore", "type": "CONCENTRIC", "entities": ["bore", "hub"]}
  ]
})
```

Remover uma entidade tem efeito em cascata: toda restrição que a usa (direto
ou por subponto) é removida e informada em
`cascaded_removals: {entity: constraints dropped}`. Leia esse campo:
senão, uma queda silenciosa de 48→12 restrições aparece três turnos depois.

## Escolher pela entidade

**Nunca** desenhe numa face, arredonde ou chanfre uma aresta nem prenda um mate a uma face sem antes chamar `list_entities` (ou `describe_part_studio` com `includeFaces: true`) e escolher a entidade lendo a descrição dela.

Boas escolhas:
- "a face de cima da placa" → filtre `type == "PLANE" and normal_axis == "+Z"`, depois `max(by origin[2])`.
- "o furo cilíndrico" → filtre `type == "CYLINDER"`, depois pelo raio.
- "as arestas externas da face de cima" → filtre arestas por `direction_axis in ("+X","+Y","-X","-Y")` em `z_max`.

Ids de face e aresta são textos como `JHK`, `JNC`, `JHl`. Passe-os sem mudar nada em `faceId` ou `edgeIds: ["JHK", ...]`.

## Conferir a regeneração

`apply_feature_and_check` (usado por toda ferramenta que altera) devolve `{ok, status, feature_id, feature_name, error_message}`. Interprete:

- `status == "OK"` → a feature saiu certa.
- `status == "INFO"` → o Onshape ajustou algo. `ok=True`, mas LEIA o `error_message`: são comuns "extrude was through-all auto-clamped" (sem problema) e "nothing was cut" (ruim: provavelmente o sentido do extrude está errado).
- `rolled_back == true` → um sketch falhou e foi desfeito; a árvore está como antes. Corrija a causa e chame de novo. Não use o `feature_id` de um `create_sketch` que falhou.
- `status == "WARNING"` → a feature saiu, mas o Onshape viu algo estranho. Leia e decida.
- `status == "ERROR"` → a feature não saiu. NÃO empilhe outras em cima. Corrija os parâmetros e reenvie com `update_feature`, ou use `delete_feature_by_name` e tente de novo.

As ferramentas de mate (`create_fastened_mate` / `create_revolute_mate` / `create_slider_mate` / `create_cylindrical_mate` / `create_mate_connector`) seguem o mesmo contrato `{ok, status, ...}`, por `apply_assembly_feature_and_check`. Um mate que vira uma instância sem avisar ainda aparece como `status="ERROR"` ou `"WARNING"` na resposta: não é preciso olhar cada mate só para achar uma recusa do solver. O teste do suporte de 2 peças com 4 mates gastou ~50 turnos com a resposta antiga, em texto corrido, já corrigida.

## Armadilha do sentido do extrude em face

Ao furar a partir de uma face +Z (por exemplo, sketch no topo da placa e extrude REMOVE para o furo), o sentido padrão é a normal do sketch, que aponta **para fora do material** (+Z, no ar). O corte não remove nada, e o Onshape devolve `INFO: nothing was cut`.

**Padrão automático (atual):** quando `create_extrude` vê `operationType=REMOVE` num sketch feito em face escolhida (qualquer plano não padrão), usa `oppositeDirection=true` para o corte entrar no material. A resposta traz em `notes` algo como `"auto-set oppositeDirection=true because this REMOVE extrude is sketched on a picked face -- cutting INTO the material, not out into air"`, para você saber o que foi decidido.

**Para mudar:** passe `oppositeDirection: false` em `create_extrude` se quiser mesmo cortar para longe da face (por exemplo, atravessar por baixo um corpo pendurado). A inversão automática só age quando `oppositeDirection` não foi passado.

## Quando medir e quando olhar

- **Meça**: paralelismo, perpendicularidade, distância entre faces conhecidas, profundidade de furo, espessura, concentricidade. É sempre mais preciso que ler a imagem.
- **Olhe** (com o crítico, se houver): simetria geral, topologia ("parece um suporte de motor?"), features a mais, furos pedidos que faltam.

`measure(entityAId, entityBId)` devolve sempre `point_distance_m`, além de `angle_deg`, das marcas `parallel`/`perpendicular` e, nos casos especiais (face com face de normais paralelas, face com ponto), de um `projected_distance_m`, que é a distância geométrica real.

## Segunda opinião do Gemini

Se `GEMINI_API_KEY` estiver definida, cada passo `inspect` do driver de CAD manda a imagem ao Gemini para uma revisão visual rigorosa. A saída vai para o arquivo .txt do snapshot. Se o Gemini discordar (feature faltando ou errada) e você confiar na conferência por texto, olhe a imagem você mesmo: o Gemini pode errar, mas costuma acertar quando diz "I don't see the ø30 housing".

## Variáveis

As variáveis ficam num elemento separado, o **Variable Studio**, não no Part Studio. Fluxo:

1. Chame `create_variable_studio(...)` uma vez por documento. Use o mesmo id de elemento em todas as gravações de variáveis do workspace.
2. `set_variable(vs_element_id, name, expression)` grava no elemento do VS, NÃO no Part Studio.
3. As ferramentas de sketch aceitam `variableWidth`/`variableHeight`/`variableRadius`/`variableCenter`, que usam esses nomes como expressões `#name`. O resolvedor percorre os VS do workspace, então qualquer Part Studio do mesmo workspace pode usá-los.

**Armadilha:** `GET variables` com o id de um Part Studio devolve `[]` mesmo com variáveis definidas: leia do elemento do VS. Se um diagnóstico disser "no variables" depois de gravar, você está lendo o elemento errado.

**Erro antigo** (corrigido em 2026-04-17, commit `[sketch-vars-face]` e6dd198): o `set_variable` usava um POST que SUBSTITUÍA o conteúdo do VS, e cada chamada apagava as variáveis anteriores. Hoje ele atualiza pelo nome. Se um sketch der WARNING citando `#varname` e você pensar "mas acabei de gravar essa variável", confira se o VS ainda tem TODAS as variáveis esperadas, não só a última.

**Defeito conhecido: `variableCenter`.** A restrição DISTANCE de cada eixo até a origem usa `localFirst: "origin"`, mas os sketches do Onshape não oferecem a origem do Part Studio como entidade local. O envio gera `SKETCH_MISSING_LOCAL_REFERENCE (WARNING)` e a variável nunca move o centro. Investigação: `scratchpad/signed-variable-center-investigation.md`. Até o auxiliar ser corrigido para usar `externalFirst` com uma consulta da feature Origin (ou existir um auxiliar de espelho):
- NÃO passe `variableCenter`. Ele falha em silêncio (o sketch ainda põe a geometria inicial, e por isso *parece* certo até você mudar a variável).
- Para furos em posição paramétrica, use **duas coordenadas explícitas por furo**. Grave as variáveis `#hole_offset` e `#minus_hole_offset`, com a segunda igual a `-hole_offset` no VS, e passe-as como valores separados no `center` de cada furo: `center: ["#hole_offset", "#hole_offset"]` no canto +,+, `["#minus_hole_offset", "#hole_offset"]` no -,+ e assim por diante. Números puros continuam valendo nos casos não paramétricos.
- `variableRadius` é seguro: usa uma restrição RADIUS que se resolve direito.

## As chamadas da API são uma cota anual

O Onshape limita as chamadas por chave a cada ano: 2.500 nos planos Free, Standard e EDU
([limites](https://onshape-public.github.io/docs/auth/limits/)). Só contam as respostas 2xx e
3xx. `get_api_usage` mostra o que este plugin gastou.

**Chapas saem do `generate_plate`.** Sem documento, ele devolve o desenho e o peso para o plano, de graça. Com um, cria sketches e extrudes nativos em 6 chamadas. **Tubos furados e espaçadores saem do `generate_tube`**, do mesmo jeito: 5 chamadas para um tubo com `converter`, de 6 a 8 com `holes`, 4 para um tipo de espaçador. **Peças que se encaixam saem do `generate_set`**: um master sketch, as peças presas a ele e a montagem; o plano diz quantas chamadas custa. Peças que a equipe vai editar à mão, e montagens, também usam features nativas.

**Uma peça, um FeatureScript.** É o caminho padrão para criar ou mudar uma peça:

1. Sem conexão: escreva o plano, obtenha a aprovação e confira as contas. Nenhuma chamada.
2. Escreva a peça inteira num só código: corpo, furos, bolsos, nome e material (`setProperty`), com as medidas principais como campos.
3. `write_featurescript_feature` uma vez: 6 chamadas, com volume, caixa, diâmetro dos furos e uma imagem. Compare com o plano.
4. Para mudar, chame de novo com o `fsElementId` e o `featureId` da primeira resposta: 6 chamadas, a mesma feature, e os valores digitados pelo usuário ficam.

Depois disso, não chame `describe_part_studio`, `set_part_properties` nem `get_features`: a resposta já tem os dados. Ponha as peças num só Part Studio, nas posições finais, e deixe o usuário inseri-lo na montagem pelo navegador, onde não custa nada.

**Guarde o saldo real.** Quando a pessoa disser os números de My Account > Developer, chame `set_api_balance` com eles. Quando ela aprovar um plano, chame com `plan` e `planCalls`: a partir daí toda ferramenta se recusa a passar desse teto, mesmo depois de um novo `/mcp`, e um trabalho que não cabe é recusado antes da primeira chamada. Grave só números que a pessoa deu, e nunca aumente um teto por conta própria. Cada resposta termina com o que custou e o que resta.

**Olhe duas vezes, pague uma.** O plugin guarda neste computador o que o Onshape responde. As ferramentas que só olham (`get_assembly`, imagens, conferência de batidas, `get_parts` e outras) reaproveitam isso até o próprio plugin mudar o documento, e dizem a data dos dados. O plugin não vê o que uma pessoa muda à mão: quando alguém editou o CAD no navegador, ou pode ter editado, pergunte e passe `fresh: true` uma vez. Ferramentas que mudam algo sempre leem o documento real. Peças de uma versão publicada de biblioteca são grátis depois da primeira leitura.

**Confira o plano antes de ele existir.** `check_plan` compara as peças, os movimentos e os parafusos planejados com as formas reais que o plugin guardou, de graça. Passe o mesmo `set` ou `belts` que você vai criar, e os parafusos com `nutAt` e `access`. Corrija o plano até ficar limpo e só então peça a aprovação.

O servidor para depois de 20 chamadas por conexão (`ONSHAPE_API_LIMITE`). Só uma pessoa aumenta ou zera. Quando ele parar, informe o que foi gasto.

- Sketch, extrude ou espelho custa 1 chamada. `trackChanges: true` soma de 2 a
  4: use só para achar um problema. Uma vista custa 1.
- Não faça um plano e um sketch para cada altura. Desenhe os contornos em um
  ou dois sketches; `create_extrude` escolhe um com `regionPoints`, começa
  em `startOffset` e corta com `THROUGH_ALL` e `targetFeatureIds`.
- Confira uma vez, no fim, com `check_part_studio` (5 chamadas).
- Ponha toda a geometria de um sketch num só `create_sketch`.
- Insira as peças com um `add_assembly_instances` (2 chamadas para qualquer quantidade).
- Gere imagem uma vez, no fim, não a cada feature.
- Leia uma biblioteca pública só para as peças de que precisa. O Onshape proíbe
  coletar dados de documentos públicos de forma automática.

## Parafusos

`plan_hardware` lê as formas que o plugin guardou e escolhe cada parafuso e porca, de graça. Mostre a tabela e os avisos, obtenha a aprovação e passe `assemble` ao `assemble_mechanism`. Parafuso ou porca que o plugin nunca mediu aparece em `read_first`: leia uma vez com `find_library_parts` e `read_component`, com o nome exato, e dali em diante é grátis.

## Mecanismos

`assemble_mechanism` faz todos os passos abaixo num só comando, com um plano grátis antes e `resume` quando para no meio. Use as ferramentas avulsas para consertar ou acrescentar uma coisa só.

Mecanismo novo vai em `subassemblies`: uma para cada conjunto que se move como uma peça só, com nomes como `0210-A-Base`, `0220-A-Braço`, e só os mates que se movem na montagem principal. Custa 3 chamadas cada uma, e depois o conjunto se move, se esconde ou se troca como uma peça só. As pastas são feitas à mão.

1. Insira as peças já na posição, com uma delas `fixed: true`.
2. Prenda cada conjunto rígido com `create_mate_group`.
3. Um slider ou revolute por movimento, com `minLimit` e `maxLimit`. Em furo
   ou eixo, o conector vai sozinho para a linha de centro. Se a peça sair
   virada, apague o mate e passe `rotation` ou `flip`.
4. Ligue os movimentos com `create_mate_relation`. Dois sliders que andam para o mesmo
   lado precisam de `reverse: true` (visto no Onshape em 2026-12-30).
5. Rode `check_motion` nos dois extremos e no meio. `clear: true` quer dizer que
   nenhum sólido se cruza e que toda peça foi conferida.

## Quando usar FeatureScript

O plugin já cobre sketch, extrude, revolve, thicken, fillet, chamfer, pattern, boolean, mate, **shell** (`create_shell`) e **plano deslocado** (`create_offset_plane`). Todo o resto, como rosca (ISO, UTS), draft, loft, sweep, corte helicoidal, pattern por caminho e fillet de raio variável, precisa de FeatureScript com `write_featurescript_feature`.

## Quando escrever uma feature própria em FeatureScript

**Antes de escrever do zero, procure em `docs/fs-cookbook/` uma receita já provada para adaptar.** Cada arquivo é um `defineFeature(...)` completo: cole em `featureScript`, mude alguns números e envie. Escrever direto as operações menos comuns gasta de 5-15 turnos em REGEN_ERROR sem explicação, que as receitas já resolveram. Índice de hoje: `helix.fs` (roscas, molas, roscas sem fim, nervuras helicoidais; evita a API `opHelix`, que tem defeito). Acrescente uma receita quando achar um padrão que funcione depois de >2 tentativas falhas.

As respostas das ferramentas trazem uma lista `hints` que aponta para esta seção; não ignore. Três gatilhos:

1. **Você fez duas vezes o mesmo padrão de 3+ features.** Rosca (sketch da hélice + sweep + cosmética), círculo de parafusos (variável + sketch + N círculos + corte + anotação), canal padrão (deslocamento + corte por sweep + fillet). Na segunda vez à mão, você paga em turnos algo que nunca se recupera.
2. **Uma ferramenta simples não dá conta.** Corte helicoidal, loft entre perfis, draft em várias faces, sweep por caminho 3D, fillet de raio variável, shell com espessura por face. Não há ferramenta MCP para isso nem vai haver; a resposta é FS. (Shell de espessura uniforme TEM ferramenta, `create_shell`. Plano de construção deslocado TAMBÉM, `create_offset_plane`. Use FS só quando a versão não uniforme ou de várias faces for necessária.)
3. **Você precisa de parâmetros por instância além do que o update_feature cobre.** Se quer que `set_variable(hole_d_m3)` mude 8 furos passantes e 8 rebaixos de uma vez, junte o par numa feature própria com os parâmetros `hole_d` + `cbore_d`. O `update_feature` só muda uma feature; numa feature própria, uma variável move a cadeia inteira.

**Modelo mínimo** (copie, adapte e passe como `featureScript` para `write_featurescript_feature`):

```
FeatureScript 2909;
import(path : "onshape/std/geometry.fs", version : "2909.0");

annotation { "Feature Type Name" : "My Custom Feature" }
export const myCustomFeature = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Length" }
        isLength(definition.length, LENGTH_BOUNDS);
        // Add more parameters here: isAngle, isReal, isInteger, isBoolean, etc.
    }
    {
        // Body of the feature -- call op* primitives from onshape/std.
        // opPlane(context, id + "plane1", { "plane" : plane(vector(0,0,1)*definition.length, vector(0,0,1)) });
        // opExtrude(context, id + "ext1", { "entities": ..., "direction": ..., "endBound": ..., "endBoundEntity": ... });
    });
```

Chamada pela camada MCP:

```
write_featurescript_feature(
  documentId, workspaceId, elementId,
  feature_type="myCustomFeature",
  feature_name="Instance name",
  feature_script="<the FS source above>",
  parameters=[{"id": "length", "type": "quantity", "value": "15 mm"}],
)
```

O orquestrador cria um Feature Studio, envia o código, lê a microversão e instancia por BTMFeature-134 com o namespace certo, `e<eid>::m<mv>`. Você recebe um `FeatureApplyResult` com o contrato de sempre, `{status, feature_id, error_message, hints}`: erros de regeneração do seu FS chegam do mesmo jeito que os das features nativas.

## ToolSearch sem desperdício

Este servidor MCP tem muitas ferramentas que só carregam quando pedidas. Cada ferramenta ainda não carregada custa uma ida e volta para trazer o esquema. **Carregue todas numa só chamada de `ToolSearch`, no começo**:

```
ToolSearch(query="select:mcp__onshape__create_sketch,mcp__onshape__create_sketch_rectangle,mcp__onshape__create_sketch_circle,mcp__onshape__create_extrude,mcp__onshape__create_fillet,mcp__onshape__create_chamfer,mcp__onshape__create_shell,mcp__onshape__create_offset_plane,mcp__onshape__list_entities,mcp__onshape__describe_part_studio,mcp__onshape__measure,mcp__onshape__get_mass_properties,mcp__onshape__export_part_studio,mcp__onshape__create_document,mcp__onshape__create_part_studio", max_results=15)
```

Economiza de 3-5 buscas por sessão. O `create_sketch` com várias entidades resolve muitos casos pequenos; prefira-o às ferramentas de uma primitiva só.

## Disciplina de iteração

Isto é uma sessão de CAD, não um script. Quando uma feature sair errada:

1. Não empilhe uma feature de "conserto". Diagnostique a que está errada.
2. `update_feature` para ajustar parâmetros, se a forma estiver perto. `delete_feature_by_name` e criar de novo, se a forma estiver toda errada.
3. Rode de novo o mesmo describe e a mesma conferência que acharam o erro.
4. Se você brigar três vezes com a mesma feature, pare e pergunte se o caminho está errado. Talvez precise de uma feature própria em FeatureScript, ou a construção deva seguir outra ordem.
