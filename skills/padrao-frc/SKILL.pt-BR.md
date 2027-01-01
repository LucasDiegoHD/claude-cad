---
name: padrao-frc
description: Padrão de projeto FRC (FRCDesign.org e CADs publicados) para peças e mecanismos no Onshape, com regras numéricas para chapa, tubo, gusset, furação, alívio, impressão 3D, organização do Part Studio e montagem. Use antes de planejar ou revisar qualquer peça de robô FRC, junto com modelar-peca ou recriar-peca. Não use para peças que não são de robô.
---

[English](SKILL.md) | **Português**

# Padrão FRC — regras para o plano e checklist para a entrega

Aplique as regras ao escrever o plano e o checklist antes de entregar. O
pedido do usuário vence a regra: siga o pedido e diga no plano qual regra
ficou de fora. Quando uma regra não se aplica, não a force.

Cada regra traz a fonte entre colchetes:

- [FD página]: FRCDesign.org, caminho da página.
- [2A] e [2C]: medido nos Part Studios de exemplo do FRCDesign (shooter e
  intake).
- [6328]: árvore do "SUPER SKETCH" do robô 2026 da 6328.
- [Simplex]: robô nacional do time, documento `b58468f70741a060a078afef`.
- [2813]: medido em três placas de 1/4" do CAD 2026 da equipe 2813, documento
  `c22fd4847bbe4fe499e73a85`. A primeira placa veio sem link; foi reconhecida
  pelo contorno.
- [2813 swerve]: medido na chapa inferior do chassi swerve da 2813, no mesmo
  documento, aba `f52a79045c8cdda4b1b55ced`. É um exemplo só.
- [placas]: medianas de 49 placas com alívio, medidas nos STEP publicados pelas
  equipes 1351 (2023), 2046 (2025), 48 (2025) e 6036 (2023). A 2046 e a 6036
  são a maioria. Mostram o que foi desenhado, não o que resiste.
- [2910]: caderno técnico 2026 da equipe 2910, em PDF.
- [4414]: caderno técnico 2026 da equipe 4414, https://2026.team4414.com.
- [ref]: `docs/references/robots-2025-2026.pt-BR.md`, com a equipe na frente. É o que a equipe
  publicou em texto, sem medir o CAD.
- [critério]: escolha nossa, sem fonte externa. A equipe pode mudar.
- [equipe]: decidido pela equipe, com a data.

## 0. Modo econômico e modo completo

As chamadas à API têm cota anual. [equipe, 2026-12-30]

- **Chapa, gusset e suporte plano:** use `generate_plate`, sem calcular bolsos à
  mão. Sem documento, ele devolve desenho, peso e avisos e não gasta chamada:
  use isso no plano. Depois da aprovação, a mesma chamada com o documento cria
  dois sketches e dois extrudes nativos, com cotas ligadas aos furos (6 chamadas).
- **Peça que a equipe vai mexer depois, e todo conjunto, como elevador:**
  features nativas, não FeatureScript. Código fechado não mostra os sketches.
  [equipe, 2026-12-30]
- **Econômico, para o resto:** a peça ou o conjunto inteiro sai em um FeatureScript,
  com `write_featurescript_feature`. O usuário edita pelos campos. Não crie
  sketch, plano nem variável no Onshape: limites e vizinhos vão no desenho do
  plano, e as regras de `Master Sketch` abaixo não se aplicam.
- **Completo, só quando o usuário pedir:** sketches e extrudes nativos, para
  quem vai estudar ou editar a peça à mão.

Diga no plano qual modo será usado. As regras de engenharia (furos, bordas,
raios, espessura, alívio) valem nos dois.

No modo completo:

- **Um sketch pequeno por assunto** no layout, com nome, em vez de um sketch com
  tudo. Contornos de peça que se cruzam dividem as regiões: evite, ou marque um
  ponto em cada pedaço. [FD best-practices/master-sketch-setup] [equipe, 2026-12-31]
- **Nenhum plano extra.** A altura vem de `startOffset`; o contorno, de
  `regionPoints`. Sketch ou plano a mais só com o motivo escrito no plano.
- Corte com `THROUGH_ALL` leva sempre `targetFeatureIds`, para não furar a peça
  vizinha.
- O que é igual ou simétrico é feito uma vez e espelhado.
- Confira posições, folgas e regiões no papel antes de enviar. Apagar e
  refazer foi o que mais gastou.
- Nome e material de todas as peças vão num FeatureScript só, no fim, com
  `setProperty` e `qCreatedBy(makeId("<id do extrude>"), EntityType.BODY)`.
- Uma conferência no final, com `check_part_studio`.

## 1. Uma peça, um corpo

Esta é a regra mais importante.

- Modele cada peça fabricada **uma única vez** no Part Studio. As cópias
  idênticas entram na Assembly. [FD best-practices/feature-tree-setup]
- Mecanismo simétrico: o Part Studio mostra **os dois lados**. Modele um lado
  e faça o outro com um `create_mirror` no fim da árvore. Na Assembly, insira
  a peça espelhada. [equipe, 2026-12-30]
- "Preciso de 4" é quantidade, não geometria. No plano, escreva
  "Quantidade: 4, repetida na Assembly".
- Não desenhe N contornos iguais e separados no mesmo sketch de um extrude
  NEW: isso cria N corpos. Não use pattern de corpo para repetir
  peça idêntica do mesmo lado.
- Antes de modelar, conte as peças fabricadas **distintas**. O número de
  corpos no fim deve ser esse, mais os espelhados.
- Um Part Studio reúne as peças que dependem do mesmo `Master Sketch`: por
  exemplo torre, trilhos e gusset. Diga no plano que outras peças entram
  nele. Se o usuário pediu só uma, liste as vizinhas e pergunte se entram.
  [equipe, 2026-12-30]
- Não deixe corpo solto, pino de teste nem sketch de teste no documento.
- COTS sem modificação não é modelado nem derivado: vai direto para a
  Assembly. No sketch, use só círculos de referência.
  [FD best-practices/feature-tree-setup]

## 2. A peça precisa ter função

Uma chapa retangular com quatro furos quase nunca é a resposta. Antes do
plano, responda; se não souber, pergunte ao usuário:

1. O que a peça une ou apoia, e onde ela prende (tubo, chapa, eixo)?
2. Que COTS encosta nela (motor, rolamento, espaçador, polia)? Cada um
   define um furo ou uma folga.
3. De onde vem a carga? Há risco de impacto fora do frame?
4. Como se monta e desmonta? A chave alcança o parafuso?
5. Qual máquina faz a peça (CNC, laser ou impressora 3D)?

## 3. Ordem da árvore

1. Origem comum do robô: centro da drivebase, no nível do chão. Vale
   também para peça isolada: ela nasce na posição que ocupa no robô.
   [FD best-practices/feature-tree-setup]
   Leia no CAD do robô a posição do mecanismo (distância até a traseira e
   deslocamento lateral) e mostre os números no plano, para o usuário
   confirmar. Sem essa medida, pergunte; não centralize por falta de dado.
   [equipe, 2026-12-30]
2. `Master Sketch`, no modo completo, mesmo para uma peça só,
   como descrito em "Como montar o Master Sketch". [equipe, 2026-12-30]
3. Um extrude por peça, a partir do `Master Sketch`. Os exemplos fazem
   parecido: um sketch rico, uma feature. [2A "Plate Main Sketch", 2C "Main Plate Master"]
4. Peças que dependem da primeira: segunda chapa, gusset, espaçador "até a
   face". [2C]
5. Alívio de peso e fillets por último. [2C]

### Conjunto: primeiro blocos, depois detalhe

Vale para mecanismo com várias peças, como elevador, intake e shooter. [4414]

1. Modele o conjunto em blocos: transmissão, eixos, entre-centros, curso e
   limites com a medida exata; chapas com o contorno mais simples possível, sem
   alívio.
2. Mostre os blocos ao usuário e espere a aprovação. Mudar de ideia aqui é
   barato. [equipe, 2026-12-30]
3. Modele as peças finais sobre os blocos aprovados, no mesmo Part Studio. O
   detalhe altera a feature do bloco; não cria outro corpo por cima.

O plano do conjunto diz o que entra em cada fase. A aprovação dos blocos não
substitui a aprovação do plano de cada peça.

### Como montar o Master Sketch

Fontes [Simplex]: Part Studios "PS DriveTrain Nacional", "PS SuperEstrutura
Nacional" e "PS Shooter" do time. Esse robô cabe em 360 mm: copie o método,
não as medidas.

- **Vários sketches pequenos, um por assunto**, com nome: chassi lateral, limites,
  caminho da peça de jogo, cada mecanismo, a transmissão dele, cada posição do que
  se move, e as vistas de cima. [FD best-practices/master-sketch-setup] [Simplex]
  O limite de 2 sketches era só para economizar chamadas e não vale mais.
  [equipe, 2026-12-31]
- O que entra, nesta ordem, só o que a peça precisa:
  1. Limites, só com linhas de construção, em **três vistas**: base (Top),
     longitudinal (Right) e transversal (Front), centrados na origem. No
     sketch, use as vistas escolhidas; mostre a terceira no plano.
     [Simplex "Limite Base", "Limite Longitudinal", "Limite Transversal"]
     Inclua configuração inicial, altura e extensão. [FD best-practices/master-sketch-setup]
  2. Drivetrain, lateral e de cima: tubos, rodas, bumper.
     [FD stage1/1d/layout-sketch] [Simplex "MS DriveTrain"]
  3. Elementos de campo com que o mecanismo interage.
     [FD best-practices/master-sketch-setup]
  4. Caminho da peça de jogo: círculos no diâmetro real, em posições
     sucessivas, com a linha de centro e as duas bordas.
     [Simplex "Caminho Artefato"] [2C]
  5. Um sketch por mecanismo: roletes, rodas, eixos, motores e distâncias
     entre centros. [Simplex "PS Conveyor Intake", "MasterSketch Shooter"]
- O que se move aparece nos **dois extremos**. Elevador: vista lateral
  estendida, lateral recolhida e frontal com todos os tubos.
  [FD stage2/2d/layout-sketch] Pivô: círculo de construção com o alcance.
  [FD best-practices/master-sketch-setup]
- **Cada parte se prende à anterior por constraint**, não por número
  repetido: limites na origem, drivetrain nos limites, caminho no
  drivetrain, chapa no mecanismo. Assim, mudar um limite move tudo.
  [Simplex] Use as referências `ext:origin` e
  `ext:<featureId>/<entidade>` nas constraints.
- Distância entre centros de correia sai de função, não de número digitado:
  `#BeltCTC_5mm(64,24,30)`. Compressão é variável: `#Compressao_Shooter`.
  [Simplex]
- Sketch totalmente definido. [FD stage1/1d/layout-sketch]
- Leia as medidas do CAD do robô; o que não existir lá, pergunte. Limites de
  regra são da temporada: confirme com o usuário e use variável.
- Contorno de chapa, gusset e furo de parafuso ficam **fora** do layout: vão
  no sketch da peça, preso aos eixos do layout. Limites, vizinhos e peça de
  jogo ficam em linha de construção.
  [FD best-practices/master-sketch-setup] [equipe, 2026-12-31]
- Use o `generate_layout`: vista lateral no plano Right (frente para a direita,
  chão em zero) e vista de cima no Top, presa à lateral.
- Intake por cima do bumper: [FD stage2/2c]
  - a peça de jogo passa **por baixo** do primeiro rolo e sobe por fora do bumper.
    Confira o contato com os rolos em todo o caminho, não só em um ponto;
  - peça baixa e dura, como um tubo de 4.5", precisa de rampa no braço: sem ela, o
    rolo que deixa a peça passar não a alcança encostada no bumper; [cálculo, 2026-12-31]
  - peça dura pede rolo macio, e peça macia pede rolo rígido;
  - velocidade na superfície do rolo: pelo menos o dobro da velocidade do robô;
  - recolhido, cabe dentro do quadro. O pivô fica em chapas presas a um tubo do chassi;
  - o motor dos rolos fica na base, e o eixo do pivô leva a força até eles;
  - redução do pivô entre 30:1 e 42:1, com os dois lados movidos pelo mesmo eixo.
- Peça isolada: limites, drivetrain e o mecanismo onde ela prende bastam.
  [critério] Se o mecanismo se move, mostre os dois extremos.

A 6328 também separa layout de peça: o "SUPER SKETCH" tem só planos,
derives e sketches com nome do subsistema, sem sólidos próprios. [6328]

Dê nome a toda feature pelo que ela é ("Main Plate", "Gusset Sketch"), nunca
"Sketch 1". [FD best-practices/feature-tree-setup]

Dimensões em polegada ("0.196 in") para furação, tubo e chapa imperial.
Meça a chapa real: policarbonato vendido como 1/4" pode ter 6 mm.
[FD design-handbook/structure/materials]

## 4. Contorno de chapa e gusset

No plugin, use a opção `plate` do `create_sketch`: ela gera furos, arcos,
tangentes e bolsos com todas as constraints. Só contorno convexo. Para tubo
retangular, use a opção `tube`.

Desenhe **de dentro para fora**: primeiro os furos, depois o contorno.
[FD learning-course/stage1/1b/exercise3]

1. Furos de fixação, rolamentos, motor e espaçadores, cotados a partir da
   **borda do tubo**, não dos furos do tubo.
2. Um arco concêntrico em torno de cada furo de extremidade.
3. Linhas tangentes ligando os arcos. Sem canto vivo externo.

| Medida | Valor | Fonte |
|---|---|---|
| Material além da borda do furo #10 | 0.25" (raio do arco 0.348") | [2A], chapa e gusset |
| Material além do furo de rolamento | 3/8" a 1/2" | [2A] |
| Chapa até o círculo primitivo da engrenagem | 0.25" | [FD 1b/exercise3] |
| Fillet interno no recorte do motor | 3/16" | [FD 1b/exercise3] |
| Fillet da bellypan | interno 1", externo 0.25" | [FD learning-course/stage1/1d/part-modeling] |

## 5. Furos

| Uso | Diâmetro | Fonte |
|---|---|---|
| #10-32 passante, e rebite 3/16" | 0.196" | [FD fasteners, 2A, 2C] |
| #10-32 para rosca | 0.159" | [FD fasteners] |
| 1/4"-20 passante | 0.257" | [FD fasteners] |
| 1/4"-20 para rosca | 0.201" | [FD fasteners] |
| Rolamento de OD 1.125" | 1.125" ou 1.128" | [FD 1b/exercise3; 1.128": 2A, 2C] |
| Ressalto do motor | 1.5" | [FD 1b/exercise3, 2A] |
| Círculo de parafusos do motor | 2", furos 0.196" | [FD 1b/exercise3] |
| Folga do corpo do motor | círculo de 2.5" | [FD 1b/exercise3] |

- Só os furos necessários: não encha a peça de furos sem uso. Elogiado por mentor da
  equipe. [equipe, 2027-01-01]
- Use #10-32 em quase tudo. 1/4"-20 só onde precisa de mais força.
- Grade de tubo: passo de 0.5", furos de 0.196". O furo da chapa que cai no
  tubo segue essa grade. [2A, 2C]
- Tubo furado sai de `generate_tube`: o desenho do plano não gasta chamada. Ele
  não tem seção padrão: pergunte a medida do tubo da equipe. Para furos nas duas
  direções, use `converter` (Tube Converter). O primeiro furo
  fica a um passo da ponta. [critério]
- Espaçador entre chapas: OD 3/8". [FD 1b/exercise3] Também sai de
  `generate_tube`, em `spacers`, com furo redondo ou sextavado.
- Confira o furo de rolamento com uma peça de teste na máquina da equipe: o
  ajuste depende da fresa ou do laser. [critério]

## 6. Material e espessura

| Peça | Escolha | Fonte |
|---|---|---|
| Chapa estrutural ou de gearbox | Al 6061-T6 1/4" | [FD materials, 2A, 2C] |
| Gusset | Al 1/8"; leve, 1/16" a 0.090" | [FD materials, 2A] |
| Peça que sai do frame e leva impacto | policarbonato 1/4" | [FD materials, 2C] |
| Cobertura e guia | policarbonato 1/32" a 1/8" | [FD materials] |
| Alta carga, quando 6061 não basta | Al 7075 | [FD materials] |
| Dente ou pista com desgaste (setor de hood, engrenagem de torreta) | 2 chapas de Al 7075 1/8" juntas | [4414] |
| Estrutura larga e leve (bumper, suporte de eletrônica) | alumínio dobrado, 0.090" ou 0.060" | [4414] |

Chapa dobrada é opção, não padrão: confirme se a equipe tem como dobrar e o raio
de dobra. O plugin não modela sheet metal; diga isso no plano.

### Peça que leva impacto

- Lateral de intake e outras peças fora do frame: aumente a espessura antes de
  aliviar. A 2910 passou a placa principal do intake de 0.25" para cerca de 0.6" e o tubo
  da frente de 1x1 para 2x2. Use como referência, não como medida pronta.
- Em chapa grossa de alumínio, prefira bolso que não atravessa: tira peso e
  mantém a face lisa. `generate_plate` só faz bolso passante. [2910]
- Divida a peça grande em partes trocáveis, unidas por parafusos. A 2910 dividiu a
  lateral do intake em duas seções, com 5 parafusos cada. Diga no plano qual parte
  quebra primeiro e como ela sai.

### Placa de gearbox

Preveja mais de uma redução na mesma placa, para trocar a velocidade sem
refazer a peça. [2910] No plano, liste as reduções previstas, com dentes e
entre-centros de cada uma, e confira que os furos não se cruzam e que a maior
engrenagem cabe. Se só uma couber, diga por quê.

Trava-rosca comum trinca policarbonato. Perto dele, use Loctite 425 ou
Vibra-Tite VC-3. [FD design-handbook/structure/fasteners]

## 7. Alívio de peso

Toda chapa de alumínio leva alívio, inclusive gusset. "Já é leve" não é
motivo para pular; só o usuário dispensa. Se a área livre for pequena, revise
o tamanho da peça antes de desistir. [equipe, 2026-12-30]

Faça depois de pronta a função. Policarbonato em peça de
impacto fica cheio. [critério, apoiado em FD 2c/robustness]

- Nervura: o padrão é 0.19" (3/16") em placa de até 1/8" e 0.25" em placa mais
  grossa. No plano, ofereça 0.15", o padrão e 0.50", com a massa de cada uma, e
  deixe o usuário escolher. As cargas não são conhecidas: não diga que uma
  opção aguenta. [placas; 2813; 0.15" também em FD 1b/exercise3, 2C]
- Parede entre furo de parafuso (até 0.27") e bolso: 0.15". Nos furos maiores,
  como rolamento, 0.25". Do furo até a borda da placa vale a tabela da seção 4.
  [placas]
- Borda entre o bolso e o contorno: igual à nervura, salvo pedido. [2813]
- Raio de canto: 0.15" por padrão. Aceita até 3/32", só com fresa de até 3/16":
  pergunte o diâmetro da fresa. [FD 1b/exercise3, 2C; 2813]
- Bolsos triangulares: nervuras ligam furo a furo ou o furo ao canto. Onde não
  cabe um triângulo inteiro, o bolso toma outra forma, contornando o anel do
  furo; não fica área cheia sem função. [2813; placas]
- Furos simétricos pedem nervuras simétricas; assimetria só com motivo escrito no
  plano. `generate_plate` avisa. [equipe, 2026-12-31]
- Não alivie a chapa presa contra o tubo, ou deixe 1/16" de material do lado
  do tubo. [FD learning-course/stage1/1c/exercise4]
- O raio do canto deve ser maior que o raio da fresa. Os exemplos usam
  0.26" e 4 mm de diâmetro. [FD 1b/exercise3, 2C]
- O FRCDesign usa a FeatureScript Part Lighten. O `lighten_plate` a insere em
  chapa que já existe, com as nervuras num sketch.

## 8. Por processo

[critério, exceto onde há fonte]

- **CNC router**: canto interno com raio maior que o da fresa, ou dogbone
  onde uma peça quadrada encaixa. Pergunte o diâmetro da fresa.
- **Laser**: perfil 2D passante, sem bolso cego nem escareado. Rosca e
  rebaixo são operações separadas. Confirme material e espessura máxima.
- **Impressão 3D**: fillet de 3/16" nas arestas; carga no plano das camadas,
  não entre elas; furo horizontal em forma de gota; inserto de metal onde o
  hex transmite torque; folga de 0.005" a 0.010" em peça que desliza no
  eixo. Não use em peça que leva choque. [FD learning-course/stage1/1c/exercise3,
  design-for-3d-printing, motion-components]
- Escolha impressão 3D para geometria difícil de usinar, espaçador, polia,
  crush block e suporte de sensor. Peça plana e carregada é chapa.

## 9. Montagem

[FD best-practices/assembly-setup]

- Uma instância por cópia da peça, todas do mesmo Part Studio:
  `add_assembly_instances` insere e posiciona todas numa chamada.
- Prefira peça simétrica, que serve dos dois lados só com translação. Peça
  girada anda para o lado contrário quando uma variável de posição muda.
- Placas, tubos e espaçadores que se encaixam saem de `generate_set`: um
  `Master Sketch` com os furos, as peças presas a ele e o assembly com um
  grupo. Mostre no plano o desenho, os avisos, o aperto dos parafusos e o
  custo (`calls`). Se passar de 20 chamadas, diga antes: a criação para e
  continua com `resume`, depois que a pessoa liberar.
- No `generate_set` as peças acompanham os furos do `Master Sketch`, mas as
  alturas não acompanham a espessura: mudou a espessura, gere de novo. Chapa a
  90°, furo na lateral do tubo, motor e rolamento ficam de fora.
- Em conjunto há um espaçador em cada furo, para acompanhar o furo. Fora dele,
  modele um de cada medida e repita no assembly. [equipe, 2026-12-31]
- Mínimo de mates. Peças estáticas juntas; uma submontagem por conjunto que
  se move.
- Parafuso atravessando tubo de 1/16" pede crush block.
  [FD design-for-3d-printing]
- Todo ponto rebitado leva ao menos um parafuso com porca. [FD fasteners]

Dê nome e material à peça com `set_part_properties`. O material é copiado de
uma peça que já o tenha; sem uma, deixe para o usuário.

Mecanismo que se move: siga "Mechanisms" da skill `onshape`. Elevador em
cascata usa um slider por estágio, ligados por `create_mate_relation` LINEAR.

COTS (rolamento, bloco, motor, engrenagem) vem da biblioteca do FRCDesign:
`find_cots`, depois `find_library_parts` para as opções, depois
`add_assembly_instances`. Não modele COTS. [equipe, 2026-12-30]

Antes da entrega, pinte as peças com `set_part_colors`: tubo `#C8CBD0`, chapa
própria `#2F6FB3`. As cores do Onshape são aleatórias. [equipe, 2026-12-30]

O plugin não faz replicate nem pasta. Liste esses passos para o usuário na
entrega.

## 9.1 Chassi swerve: chapa inferior

O módulo da equipe é o SDS MK4i, o quadro é sempre quadrado e a chapa é sempre
de alumínio. O contorno e os furos das bordas quase não mudam; os do meio mudam
conforme o robô. Pergunte em todo robô: tamanho do quadro, espessura da chapa,
parede dos tubos, posição dos tubos atravessados e o que vai no meio. [equipe,
2026-12-31]

Medidas da chapa da 2813, com o centro do robô na origem. Servem de ponto de
partida.

| Medida | Valor na 2813 | Como se liga ao resto |
|---|---|---|
| Chapa por fora | 26.96" x 26.96" | [conclusão] quadro de 27" menos 0.02" por lado |
| Espessura | 1/16", sem bolsos de alívio | exceção à seção 7. A equipe achou fina e usou 4 mm no teste: pergunte. Com 4 mm, faça alívio em triângulos (`lighten_plate`) |
| Furos das bordas | linha a 13" do centro, nos 4 lados | [conclusão] centro de um tubo de 1" de largura |
| Alcance desses furos | de -5" a 5", passo de 0.5", 21 por lado | param antes do recorte do canto |
| Recorte do canto | começa a 5.5" do centro, chanfro a 45° em x + y = 16" | deixa o canto livre para o módulo |
| Raios do contorno | 0.25", internos e externos | |
| Tubo atravessado | 3 fileiras, em y = 4", 4.5" e 5", passo de 0.5" | [conclusão] tubo de 2" de largura, com a borda em 5.5" |
| Furos da grade | 0.196" | rebite 3/16" ou #10, seção 5 |
| Fendas | 4, de 0.124" de largura e 1" entre centros | uso não informado |

- Comece pelo quadro e pelo módulo. A chapa sai deles: linha de furos = meio
  quadro - 0.5", recorte = onde o módulo começa.
- Quadro de outro tamanho: mantenha as medidas do canto e mude o meio. Da borda
  do quadro, o recorte começa a 8" e o último furo fica a 8.5". Do canto, o
  chanfro passa em x + y = 11". [conclusão]
- **Nada entra no giro da roda.** No MK4i a roda gira num círculo de 2.1875" de raio,
  com centro a 2.625" das duas bordas, do chão até 3.75". Esse círculo entra na faixa
  do tubo de 1". [bloco MK4i do app do FRCDesign]
- **Tubo do quadro não vai até o canto.** Ele começa a 4.25" da borda: comprimento =
  quadro - 8.5". Quadro de 27" leva 4 tubos de 18.5". Travessa entre os tubos: quadro -
  2". Não digite esses números: use `cut_list` de `generate_chassis_plate`, e
  `tubes_set` para modelar. [medido na 2056, 2910, 1778 e 1678: 4.25" em todos]
- O primeiro robô saiu com tubos de 27" e 25", atravessando as rodas. [mentor da
  equipe, 2027-01-01]
- Em robô com swerve, passe `swerve: {frame}` com a peça na posição real, em
  `generate_set`, `check_plan` e `assemble_mechanism`. Chapa avulsa, tubo avulso e
  FeatureScript vão em `solids` de `check_plan`. Placas, caixa, anel
  e encoder do módulo, e o giro da roda: nenhuma peça entra. O `generate_set` recusa. Motor só avisa,
  porque o tamanho muda. Tubo do quadro com mais de 2" de altura: passe `tubeHeight`.
- Confira `tube_ends` no plano: cada ponta de tubo diz em que peça encosta. Ponta com
  folga pequena quase sempre é comprimento errado.
- MK4i, medido da borda de fora do quadro: centro da roda a 2.625", chapa
  principal até 6.69", módulo inteiro até 7.48". Distância entre rodas = quadro
  - 5.25". [desenho am-4756 da AndyMark]
- MK4i: tubo de 1" de largura e 2" de altura, com a linha de furos a 0.5" da
  borda. A base do tubo fica a 1.75" do chão. [desenho am-4756; 1.75" = 3.75" -
  2.00"] Prende com seis parafusos #8-32 x 2.5". [guia de montagem da SDS, Rev2]
  Os seis furos ficam a 4.5", 5.5" e 6.5" da borda de fora, três em cada tubo do
  canto, na linha de 0.5". [desenho am-4756]
- Nessa mesma linha, a placa do MK4i tem 16 roscas 10-32 para prender outras
  peças: a 1", 1.5", 2", 3", 3.5", 4", 5" e 6" da borda. As posições 0.5" e 2.5"
  já têm parafuso do próprio módulo: não use. [desenho am-4756]
- MK4i ocupa o canto até 6.81" do chão e 7.48" das duas bordas. O caminho fácil é
  apoiar a torre fora desse quadrado (seção 9.3). Perto dos motores há vãos, que as
  equipes usam para placas finas e eixos: só com a conferência.
- Essa faixa não é livre inteira: o anel do MK4i entra 0.3" nela perto do canto.
  Poste de 1" de fundo começa a 4" ou mais da borda lateral. Depois de montar,
  rode `check_assembly_interference` com `instanceIds` dos módulos e do que está
  em volta. [medido na imagem do Onshape, 2026-12-31]
- "Block Swerve - SDS MK4i" da biblioteca: origem no canto do quadro, no topo da
  placa principal. Sem giro é o módulo traseiro direito; gire 90° em Z para o
  dianteiro direito, 180° e 270° para os seguintes. Topo da placa a 100.1 mm do
  chão. [medido na imagem do Onshape, 2026-12-31]
- O recorte a 8" deixa 0.52" até o módulo. A chapa da 2813 tem o topo a 1.75"
  da origem, a mesma altura da base do tubo: ela vai por baixo dos tubos.
  [conclusão]
- Tubo e chapa usam a mesma grade de 0.5" a partir do centro do robô. O Tube
  Converter também centraliza a grade no tubo, por isso os dois combinam quando
  o tubo está centrado no robô. Confira as fileiras: o padrão dele na face de
  2" é ±0.75", e nesta chapa elas estão em 0 e ±0.5".
- Elétrica: reserve os furos de cada componente antes de fechar a chapa. Há
  quatro furos de 0.159" em volta do centro, a ±0.569", e outros grupos fora da
  grade. A descrição não diz que componente vai em cada um: pergunte.
- Não deduza da chapa: altura e parede dos tubos, material, chapas de
  cima, bumper e posição da bateria.
- A chapa sai de `generate_chassis_plate`: o plano não gasta chamada, e cada
  fileira é um furo com repetição. Ao mudar o quadro, troque também a quantidade
  em cada repetição: mais 2 furos por polegada.
- O tubo atravessado precisa ter furos nas fileiras da chapa. Para as fileiras
  padrão do gerador, ±0.5", use `converter` com `wideFace: CITRUS` no
  `generate_tube`.

## 9.2 Intake e braço: o que equipes fortes aprenderam

Compare o plano com esta lista e diga no plano onde ele foge. A regra da equipe
vence: aqui, rolo é eixo de 1/2" com rodas, mesmo que a 254 e a 2056 usem tubo.

**Pivô e braço**

- Coroa grande presa por 1/4"-20 que atravessa as duas placas do braço, com
  espaçador. #10-32 em uma placa só quebrou. [2910 ref]
- Pivô em policarbonato: 1/4"-20, espaçador de alumínio e arruela larga, para não
  trincar. Melhor ainda, placas de alumínio prendendo a de policarbonato. [254 e 2056 ref]
- Junte os dois lados do pivô com um eixo, para o braço não torcer. [2056 e 2910 ref]
- O eixo dos rolos pode passar por dentro do pivô: o motor fica no robô. [2056 ref]
- Toda corrente precisa de esticador: em linha, came ou pivô em rasgo. [2056 e 2910 ref]

**Intake por cima do bumper**

- Rolo com carga e polia pequena: a correia pula dente. Prefira corrente ou
  engrenagem, ou polia maior. [2910 ref]
- A primeira barra que bate na parede é a que entorta: 1/4" e 3/8" não bastaram, aço
  de 1/2" sim. [2910 ref]
- Rolo de cima ou da frente flutuante, com mola ou elástico, para a peça entrar de
  qualquer lado. [254 e 2056 ref]
- Aperto no coral: 1/8" nominal com roda macia. Faça protótipo. [2910 ref]

**Números para comparar, não para copiar**

| Item | Valores publicados |
|---|---|
| Redução do pivô do intake | 43,2:1 (254) e 51:1 (2056), com um X44 |
| Redução do pivô de braço grande | 120,83:1 com três X60 (2910), 123,45:1 com quatro (6995) |
| Tempo de abertura do intake | cerca de 0,15 s (254); meta geral de 0,25 a 0,5 s (2910) |
| Velocidade na superfície do rolo | cerca de 15 pés/s (254) |
| Largura do intake | 20" (2056) |

**Oficina**

- Meça a chapa antes de cortar: 1/4" pode vir com 6,7 mm. [1690 ref]
- Parafuso na ponta de eixo leva trava-rosca. [2813 ref] Perto de policarbonato, veja a
  seção 6.
- Cubo ou engrenagem impressa não serve onde o mecanismo pode travar. [2813 ref]

## 9.3 Geometria medida em robôs que competiram

Medido nos arquivos STEP do repositório aberto do FRCDesign, em 2027-01-01. Tabela e
fontes em `docs/references/measured-geometry.pt-BR.md`. São pontos de partida: a medida da
equipe manda.

**Chassi**
- Tubo do quadro: 1" de largura, 2" ou 3" de altura, começando a 4.25" da borda.
- Travessa encosta na face de dentro dos dois tubos: quadro - 2".
- A chapa de baixo fica encostada embaixo dos tubos e recorta os quatro cantos.
  [5 dos 6 robôs; na 359 ela fica em cima]
- Para baixar o robô, as equipes trocam a altura do tubo ou o kit do módulo. O módulo
  fica na mesma altura do chão.

**Torre, elevador e pivô: de onde sai a força**
- A torre fica em cima de um tubo do chassi, na mesma faixa de x ou de y. Não apoie
  torre só na chapa de baixo.
- Quando não há tubo ali, crie a travessa primeiro. Na 1778 e na 2056, um tubo 2x2
  encosta por dentro no tubo lateral e a torre sobe de cima dele.
- Torre alta tem escora inclinada de tubo 1x1. Na 1778 e na 2056 ela vai até o tubo de
  trás do quadro e pega a torre a 60% ou 70% da altura. Na 1678 ela vai até a travessa.
- A largura da torre sai do módulo. Se a escora desce até o tubo de trás, a face de fora
  dela fica a no máximo meio quadro - 7.5" do centro: 7" em quadro de 29", como na 1778, e
  6" em quadro de 27". Torre mais larga pede escora até uma travessa. [conclusão]
- Junta de tubo com tubo: gusset de 1/8" nas duas faces. Na 1778 ele tem 6.75" de altura
  e cobre a travessa e a torre.
- Caixa de redução do pivô: duas placas de 1/4" com o tubo de 1" no meio, uma em cada
  face. As placas encostam no tubo. [2910]

**Folgas entre o que se move**
- Estágio de elevador dentro do outro: 0.25" de cada lado. [1778 e 2056] Largura de
  fora do estágio = vão da torre - 0.5".
- Braço telescópico de tubos lado a lado: 0.5" de cada lado. [1678]
- Lateral do intake até o suporte fixo: cerca de 0.5". [1778]
- O bloco de rolamento ocupa 1" na ponta de cada tubo: no topo da torre, e embaixo do
  estágio e do carro. Reserve esse espaço na altura. [1778 e 2056]
- O gusset da base da torre começa 0.3" depois da face de dentro dela, para o bloco
  passar. [1778]
- Curso do estágio: 29" em torre de 36" na 1778.

**Intake por cima do quadro**
- As placas que seguram o pivô ficam na face de fora do tubo lateral. O eixo vai de
  um lado ao outro, e as laterais do braço giram entre elas. [1778]
- Laterais de 1/4" ligadas por travessas de chapa dobrada ou tubo, nunca só pelos eixos.
  [1778; a proibição é conclusão]

**Ordem para acertar a geometria**
1. Quadro e módulos. 2. Travessas. 3. Torres sobre as travessas. 4. Escoras e gussets.
5. O que se move, com as folgas. 6. Motores. 7. Furos, só onde há parafuso ou rebite.

Escreva no plano, para cada peça: em que encosta, o que a prende e a conta do
comprimento. Peça sem resposta nessas três perguntas não está pronta.

## 10. No plano

Acrescente ao plano da peça:

- Função em uma frase e as respostas da seção 2.
- Posição do mecanismo no robô, com os números e de onde vieram.
- Que outras peças vão nesse Part Studio, agora ou depois.
- Conjunto: o que entra nos blocos e o que fica para o detalhe.
- Peça de impacto: espessura, tipo de bolso e como se troca.
- Gearbox: as reduções previstas.
- O modo (econômico ou completo) e quantas chamadas deve gastar.
- No modo completo, quais sketches formam o `Master Sketch`, o que cada um mostra e de onde veio cada limite.
- Bolsos de alívio: quantos, onde, nervura (as três opções), borda, raio e massa antes e depois.
- Peças distintas e quantidade de cada uma.
- Processo, material e espessura.
- Tabela de furos: uso, diâmetro, quantidade, de onde é cotado.
- Regras deste padrão que ficaram de fora, e por quê.

## 11. Checklist da entrega

Confira no modelo, não de memória. Comece por `check_part_studio`, que confere
sozinho nomes, status, material, número de peças e diâmetros. O resto é com
você. Mostre o resultado item a item. No modo econômico, pule os itens de
sketch e de `test_variable`:

- [ ] Corpos no Part Studio = peças distintas + espelhadas
      (`check_part_studio`).
- [ ] Nenhum sketch ou feature com ERROR ou WARNING.
- [ ] Nenhuma feature com nome padrão; nenhum corpo ou sketch de teste.
- [ ] Todo furo está na tabela da seção 5 ou justificado no plano.
- [ ] Material além da borda de cada furo #10 ≥ 0.25".
- [ ] Contorno externo sem canto vivo.
- [ ] Layout com um sketch por assunto, e nenhum plano extra sem motivo no plano.
- [ ] O `Master Sketch` vem antes das peças e mostra limites, drivetrain e
      mecanismo, com os extremos do movimento.
- [ ] A peça está na posição que ocupa no robô.
- [ ] `test_variable` feito nas variáveis de posição e de tamanho, com um
      valor de cada lado do atual. A que só move a peça dá `same_shape: true`.
- [ ] Peça com nome, material e cor.
- [ ] Alívio feito, ou dispensado pelo usuário.
- [ ] Vista 2D de cada sketch do `Master Sketch` mostrada ao usuário (`render_sketch`).
- [ ] Furos sobre tubo no passo de 0.5".
- [ ] A peça sai na máquina escolhida (seção 8).
- [ ] Lado oposto feito com espelho; outras cópias, na Assembly.
- [ ] Antes de criar: `check_plan` com as peças do plano, os parafusos (com porca e
      `access`) e a montagem, incluindo os módulos do swerve. Não gasta chamada.
- [ ] Robô com swerve: peça conferida com `swerve`, na posição real. Assoalho e tubo fora
      do giro das rodas.
- [ ] Comprimento de cada tubo com a conta escrita no plano (de onde até onde), e seção
      que a equipe tem.
- [ ] Mecanismo que se move ou sai do bumper: comparado com a seção 9.2.
- [ ] `check_assembly_interference` com `clear: true`.
- [ ] Mecanismo que se move: `check_motion` nos dois extremos e no meio, com
      `assembly_box_mm` dentro dos limites de altura e extensão.
- [ ] Massa e lista de peças de `get_assembly_report` mostradas ao usuário.

Item reprovado: corrija dentro do plano aprovado, ou pare e mostre o que
mudaria. Não entregue como pronto.

Quando o usuário corrigir uma peça, proponha a correção como regra nova
nesta skill, nos dois idiomas, com a fonte "[equipe, AAAA-MM-DD]".
