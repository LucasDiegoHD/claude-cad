---
name: contexto-equipe
description: O que o Claude já aprendeu modelando com a equipe no Onshape. Preferências decididas pelo mentor, forma de trabalhar, qual gerador usar e quanto custa, limites e erros conhecidos da API do Onshape e o que foi ou não testado de verdade. Carregue no início de qualquer trabalho de CAD da equipe, antes de padrao-frc, modelar-peca ou recriar-peca.
---

[English](SKILL.md) | **Português**

# Contexto da equipe

Regras de engenharia e suas fontes ficam em `padrao-frc`; convenções do
Onshape, em `onshape`. Aqui fica o que veio do trabalho com a equipe. O pedido
da pessoa vence qualquer preferência abaixo.

## Como trabalhar

- Mostre o plano de cada peça ou conjunto e espere a aprovação explícita. Vale
  também em execução sem acompanhamento.
- Fale no idioma da pessoa, com palavras simples: quem pede pode não programar. Diga
  onde clicar.
- Antes de gastar, diga quantas chamadas vai usar. Depois, quantas usou.
- Não automatize o navegador nem a sessão do Onshape. Não apague nem
  compartilhe documentos. Não ligue a API nem aumente o limite de chamadas.
- Chaves nunca vão no chat nem no código.
- Peça vinda de outra equipe: registre a equipe e o link de origem. Aprenda o
  estilo e as medidas; não copie a peça.
- Separe o que foi testado do que não foi, e diga o que a descrição não
  permite saber.

## Preferências

- Peça que a equipe vai editar, e todo conjunto, tem sketches nativos. Sketch
  preto (totalmente definido), com cotas que movem o resto.
- Conjunto nasce de um Master Sketch do mecanismo no robô: chassi, bumper, chão,
  peça de jogo, rolos, motores, transmissão e posição recolhida. Um mapa só com
  os furos das placas não serve. Placa e furo de parafuso ficam fora dele.
  [equipe, 2026-12-31]
- A peça nasce na posição do robô. Lateral de intake, elevador ou braço vai no
  plano Right; no Top, o mecanismo sai deitado, virado 90°.
  [equipe, 2026-12-31]
- Só furo passante. Não proponha escareado.
- Alívio de peso em toda chapa de alumínio, simétrico quando os furos são
  simétricos. Ofereça as três larguras de nervura no plano.
- Chapa de chassi: alívio em triângulos, com o `lighten_plate`: um sketch só e a
  FeatureScript Part Lighten. A equipe não gostou do alívio dividido em vários
  sketches. Pergunte antes
  quais tubos apoiam na chapa e que áreas ficam cheias, como a da bateria.
  [equipe, 2026-12-31]
- Não deixe triângulo cheio por causa de um furo: a equipe achou estranho. O
  furo ganha um anel e nervuras até os cantos ou até o furo vizinho, e o que
  sobra vira bolso com a forma que couber. O `lighten_plate` já faz assim.
  [equipe, 2026-12-31]
- Furo novo fica acima do alívio na lista de features e ganha parede sozinho. Se
  ele ficar solto no meio de um bolso, o Part Lighten avisa: rode o
  `lighten_plate` de novo ou desenhe uma linha até ele no sketch do alívio. Rodar
  de novo apaga linhas feitas à mão nesse sketch.
- Não use o CheeseIt!: a equipe achou pesado e pouco confiável.
- Espaçador avulso: um de cada medida, e as cópias no assembly. Em conjunto do
  `generate_set`: um em cada furo.
- Rolo de intake, funil ou shooter: eixo sextavado de 1/2" que gira, com rodas da
  biblioteca. Não use tubo grosso de policarbonato como rolo.
- Tubo: pergunte seção, comprimento, parede e furos antes do plano. Sem resposta
  sobre parede e furos, use `converter: {}`: 1/8", furo de 0.196", passo de 0.5".
- Motor, rolamento, bloco e engrenagem vêm da biblioteca do FRCDesign.
- O diâmetro da fresa ainda não foi definido: o raio de canto fica em 0.15".

## Qual ferramenta usar

| Pedido | Ferramenta | Chamadas para criar |
|---|---|---|
| Chapa, gusset, suporte plano | `generate_plate` | 6 |
| Tubo furado nas duas direções | `generate_tube` com `converter` (Tube Converter) | 5 |
| Tubo com furo solto, trecho sem furo ou uma direção só | `generate_tube` com `holes` | 4, mais 2 por direção furada |
| Espaçador | `generate_tube` com `spacers` | 4 |
| Correia ou corrente, sem dentes | `generate_belts` | 1 por grupo de mesma altura e largura, 1 por altura e 2 da conferência; 3 a mais para entrar na montagem |
| Provar que o mecanismo se move, com imagem | `check_motion` com `view` e `overlaps: false` | 4, mais 2 com limites e 3 por posição |
| Tubos do quadro swerve, no comprimento certo | `cut_list` e `tubes_set` de `generate_chassis_plate`, depois `generate_set` | o plano informa em `calls` |
| Chapa de baixo do chassi swerve | `generate_chassis_plate` | 10, mais 3 por direção com tubo atravessado |
| Alívio em chapa que já existe, ou refazer depois de mudar furos | `lighten_plate` | 7; 7 ou 8 para refazer |
| Layout (Master Sketch) do robô ou mecanismo | `generate_layout` | 1 por sketch |
| Peças que se encaixam, com rolamento, eixo e engrenagem | `generate_set` com `components` | o plano informa em `calls`; componente não soma |
| Distância entre eixos, redução, correia e corrente | `plan_transmission` | 0 |
| Peça que a equipe já tem pronta nos modelos | `use_template` | 1 pela cópia e 3 por todas as medidas; 1 para cadastrar |
| Montagem nova, com uma submontagem por conjunto que se move | `assemble_mechanism` com `subassemblies` | 3 por submontagem, 1 para colocar tudo e 3 por mate |
| Escolher parafusos e porcas de uma montagem | `plan_hardware` | 0 com a montagem na memória; 1 por medida nova da biblioteca, uma vez só |
| Medir peça nova da biblioteca para o `generate_set` | `find_cots`, `find_library_parts`, `read_component` | até 3 por peça, uma vez só |
| Várias variáveis, ou várias medidas no mesmo Part Studio | `set_variable` com `variables`, `update_feature` com `features` | 2 ou 3 no total |
| Peça que não cabe nesses | `write_featurescript_feature` | 6 |
| Peça de CAD público, sem API | `docs/public-part-step-by-step.pt-BR.md` | 0 |

O plano dos geradores não gasta nada (o do `lighten_plate` gasta 2 ou 3, porque
lê a chapa): refaça quantas vezes precisar. Olhe
o desenho antes de mostrar, e leia os avisos.

Em conjunto, faça nesta ordem: `plan_transmission`, `generate_layout` com os
eixos em `shafts_mm`, e `generate_set` no mesmo Part Studio, com `plane` e
`layout`, que prende os furos dos eixos ao layout. O `at` do furo tem que ser o
mesmo ponto do layout. No segundo `generate_set` do mesmo Part Studio,
passe em `existingParts` quantos sólidos a aba já tem. Já medidos: rolamento e eixo de 1/2" sextavado arredondado
e engrenagem de corrente #25 de 16 dentes. Motor e engrenagem ainda precisam do
`read_component`. O Kraken X60 da biblioteca tem a origem na face de montagem e o
eixo para +Z: leia com `axis: z` e `seat: origin`. Componente não acompanha furo movido no Master Sketch.

Antes de furar as placas, confira três coisas na transmissão: se a loja vende
aquelas rodas e aquela correia (WCP #25 sextavada de 1/2" vai só até 24 dentes),
se a corrente passa por cima de cabeça de parafuso, e o sentido de giro de cada
rolo. Correia e corrente mantêm o sentido; engrenagem inverte.

O alívio das placas do `generate_set` usa o Part Lighten: o sketch tem só as
nervuras, e a parede é a mesma na borda e em todo furo (`wall`, 0.25").

Peça o link da aba do Part Studio: o endereço já traz os três ids, e achar a
aba pela API custa uma chamada.

## Onshape: o que já deu errado

- **Cota quase no fim:** em 31/12/2026 a conta estava em 2.393 de 2.500. Ferramenta
  nova se testa no simulador (`tests/onshape_sim.py`), nunca no Onshape. Antes de
  gastar: `check_plan`, plano com custo, aprovação e `set_api_balance` com o teto.
- **`429 Too Many Requests`** não é a cota anual: é um limite por tempo, e a
  mensagem diz quantos minutos esperar. Chamada recusada não conta na cota.
  Não insista antes do prazo. É comum na leitura de medidas que os geradores
  fazem no fim; nesse caso eles conferem pelo volume.
- **Sketch pesado:** um com 704 restrições passou de 30 s sem resposta. Divida em
  sketches de até umas 250. Outro, com só 131, também travou. Causa provável:
  linhas presas umas às outras em cadeia. Com os pontos medidos direto da origem,
  o mesmo desenho foi aceito. Sem resposta, a feature pode ter sido criada: olhe a
  lista antes de tentar de novo.
- **Cotas que não aparecem, ou sketch vermelho ao trocar uma cota na tela:** as
  restrições foram criadas sem identificador. A tela mostra só uma das cotas, e
  editar pode dar `Sketch could not be solved`, embora o status pela API seja OK. O
  plugin já põe os identificadores. Sketch criado antes de 2026-12-31: qualquer
  `edit_sketch` nele completa os que faltam.
- **Totalmente definido** não aparece na resposta. Peça à pessoa que abra os
  sketches e diga se as linhas estão pretas.
- **Parou no meio:** mande `resume` ao `generate_set`. Se uma feature ficou
  vermelha, a pessoa a apaga antes, e ela sai do `resume`.
- **Parâmetro novo de feature nativa:** confira no código-fonte padrão do
  Onshape se ele tem valor inicial. `startOffset` falhou, sem mensagem, por
  faltar `startOffsetOppositeDirection`.
- **FeatureScript:** use só letras sem acento nos nomes de funções e campos. Um
  `ç` impediu a feature de aparecer. `box` é palavra reservada: não serve como
  nome de variável.
- **Variável:** o Variable Studio precisa ser inserido no Part Studio, acima da
  feature, para `#nome` funcionar.
- **Depois de atualizar o plugin,** a pessoa roda `/reload-plugins` e, se a
  ferramenta nova não aparecer, `/mcp`.

## Testado de verdade no Onshape (2026-12-31)

- `generate_plate`: placa com alívio, bolsos acompanhando o furo movido.
- `generate_tube`: tubo 2" x 1" com 78 furos, espaçador sextavado e tubo 2" x 1"
  x 8" com o Tube Converter: os furos aumentam sozinhos com o comprimento
  (volume ainda não conferido).
- `generate_chassis_plate`: quadro de 27" com um tubo atravessado; volume e furos
  iguais ao plano, e o contorno acompanhou a troca do quadro.
- `generate_set`: duas placas, um tubo ao longo de X e quatro espaçadores, com
  assembly acompanhando o Master Sketch.
- `generate_set` com `components`: módulo de rolos com 2 laterais, 6 travessas e
  21 peças da biblioteca, em 20 chamadas com a leitura da roda e do motor. Um
  Part Lighten aliviou as 2 laterais, com volume igual ao plano. O mentor conferiu
  a montagem e as linhas pretas.
- `lighten_plate`: chapa de chassi com um tubo ao longo de X. Achou um furo novo
  no sketch da chapa e refez o alívio no mesmo sketch. As nervuras até os furos
  saíram como no plano, mas entraram por `edit_sketch` e `update_feature`: a
  leitura da chapa ficou sem resposta nesse dia.

- `generate_layout`: layout de intake com 9 sketches em 9 chamadas, linhas pretas. Na
  tela, a troca da largura do quadro e da distância entre o pivô e o rolo funcionou.

- `generate_set` com `plane: Right`, `layout`, `resume` e `existingParts`: braço e base do
  intake no Part Studio do layout, com volumes e posições iguais ao plano. O Part
  Lighten funcionou nesse plano.
- Montagem que se move: uma montagem só, um grupo para a parte parada, outro para a que
  gira e um `create_revolute_mate`. Esse comando aceita só instância direta; para peça
  dentro de submontagem, use `assemble_mechanism` com `subassemblies`.
- `assemble_mechanism` com `subassemblies`: submontagem de 2 peças, inserção e giro com
  limites apontando para uma peça dentro dela, em 7 chamadas, como no plano. O Onshape
  ignora `fixed` em submontagem: o mate moveu a base. Fixe a base à mão, com Fix.
- `TOP_AXIS_POINT` e `BOTTOM_AXIS_POINT` seguem o eixo do furo, não o "para cima" do robô:
  em duas placas deitadas saíram trocados. Confira a posição depois do mate.
- `assemble_mechanism` com `delete` e `move`: os dois em 1 chamada.
- `plan_hardware`: achou os furos de três placas, uma delas solta e duas na submontagem, em
  2 chamadas de leitura.
- `update_feature` com `features`: duas espessuras em 3 chamadas.
- `use_template`: cópia de aba dentro do mesmo documento, em 1 chamada.

Só com testes no computador: `use_template` para outro documento ou trocando medidas;
colocar na montagem os parafusos do `plan_hardware`; a vista de cima do `generate_layout` acompanhando a lateral; `lighten_plate` criando sozinho as nervuras até os
furos, furo abaixo do alívio, recorte
ou área reservada; chapa de chassi e alívio com tubo ao longo de Y ou mais de um
tubo; espaçador de furo redondo avulso, tubo em pé ou ao
longo de Y, espaçador sextavado em conjunto e placa de conjunto com contorno
próprio. Avise a pessoa ao usar um desses pela primeira vez.

Nenhum gerador calcula resistência.

## Quando a pessoa corrigir algo

Se a correção vale para a equipe toda, e não só para esta peça, escreva a regra
em uma ou duas linhas, com a data, e ofereça para acrescentar aqui ou em
`padrao-frc`, nos dois idiomas. A pasta do plugin instalado é trocada a cada atualização: a regra
só chega aos outros mentores pelo repositório. Sem acesso a ele, entregue o
texto pronto para mandar a quem cuida do plugin. Nunca inclua nome, e-mail,
chave ou link particular.
