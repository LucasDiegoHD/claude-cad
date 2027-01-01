[English](README.md) | **Português**

# Jarvis Onshape MCP

Plugin do Claude Code que deixa o Claude usar o CAD do Onshape de verdade: sketches,
extrudes, fillets, mates, medidas paramétricas com Variable Studios e features próprias em
FeatureScript. Toda ferramenta que altera algo devolve um relato estruturado: o que mudou,
que avisos o regenerador deu e dicas para o próximo passo. As imagens PNG de várias vistas
voltam como conteúdo de imagem, e o Claude enxerga a peça.

Inclui uma skill de decomposição visual que guia o Claude na leitura de uma
imagem de referência de engenharia *antes* de construir. Os dados de teste por trás
desse fluxo estão em `RESEARCH.md`.

> "parecia muito mais com escrever código do que qualquer coisa que já tentei com uma ferramenta de CAD com LLM."

## O que você recebe

- **A verdade a cada mudança.** Toda ferramenta devolve `{ok, status,
  feature_id, feature_name, error_message, changes?, hints?}`. Falhas silenciosas de
  regeneração aparecem, e os avisos vêm com a correção sugerida.
- **Visão.** `render_part_studio_views` e `render_assembly_views` devolvem
  PNGs sombreados (front/top/right/iso). `crop_image` amplia regiões.
  `load_local_image` guarda uma imagem de referência (desenho, foto, esboço)
  enviada pelo usuário, para recortar do mesmo jeito. `compare_to_reference`
  gera a imagem da peça em andamento e a monta logo abaixo da
  referência, para comparar as duas numa imagem só.
- **Skill de decomposição visual.** `/skill vision-decompose`: quando o
  usuário manda uma imagem de referência e pede para construir, a skill
  conduz uma passada estruturada de ampliar e descrever *antes* de
  construir. O resultado é uma árvore de features que o usuário confere. Medimos
  que isso troca "o agente olha por cima e constrói a forma errada" por "o agente
  lê com cuidado, pede confirmação e só então constrói". Veja o
  texto da pesquisa abaixo.
- **Leitura de desenho (OCR).** `extract_drawing_dimensions` roda o Tesseract em um
  desenho de engenharia e devolve toda cota numérica (comprimento / raio /
  diâmetro / rosca / ângulo / quantidade) agrupada por tipo, com a posição em pixels.
  Use em PNGs difíceis, em que o texto pequeno das cotas se perde
  quando o Claude reduz a imagem.
- **Entidades com a normal para fora.** `list_entities` devolve ids de face
  estáveis, tipos de superfície e normais, para as próximas features acertarem a geometria
  sem adivinhar.
- **Diferença geométrica por feature.** Depois de cada feature vem um bloco
  `changes:` com a mudança da caixa, da quantidade de peças e da massa: você vê o efeito
  antes de gerar imagem.
- **Medidas paramétricas.** Variable Studios desde o início. `set_variable`
  atualiza pelo nome, e passar de NEMA 17 → NEMA 23 é trocar alguns valores.
- **Saída por FeatureScript.** `write_featurescript_feature` deixa o Claude
  escrever uma feature própria (hélices, roscas por sweep, shells com
  parâmetros) quando as ferramentas simples não bastam. Erros de regeneração
  mostram o texto do aviso do FS.
- **Dicas.** Quando uma feature falha de um jeito conhecido, a dica aponta
  a correção (`BOOLEAN_SUBTRACT_NO_OP → oppositeDirection`,
  `SKETCH_DIMENSION_MISSING_PARAMETER → add missing variable`, …).
- **Montagem.** Mates fastened, slider, revolute e cylindrical; sistemas de coordenadas
  de face; alinhamento de instâncias; conferência de sólidos que se cruzam e de movimento.

## Instalar

**Mentores: sigam o [INSTALL.pt-BR.md](INSTALL.pt-BR.md), passo a passo.**

```
/plugin marketplace add LucasDiegoHD/claude-cad
/plugin install jarvis-onshape-mcp@jarvis-onshape-mcp
```

Este é um fork do [ReshefElisha/jarvis-onshape-mcp](https://github.com/ReshefElisha/jarvis-onshape-mcp).
O original não tem os geradores de chapa, tubo e conjunto.

O Claude Code pede um par de chaves do Onshape, criado em
[dev-portal.onshape.com](https://dev-portal.onshape.com/), e o guarda no cofre de
credenciais. A API começa desligada: planos e desenhos funcionam sem ela, e
a opção "Usar a API do Onshape" a liga.

Mensagens, desenhos e nomes de features seguem o idioma do computador: português, ou
inglês nos demais. A opção "Idioma" (`en` ou `pt`) troca.

### Requisitos

- [uv](https://docs.astral.sh/uv/) no PATH (`brew install uv` ou o
  instalador oficial). O plugin inicia o servidor MCP com `uv run`.
- Claude Code no desktop ou no terminal, com suporte a plugins.
- Uma conta do Onshape.

## Começo rápido

Depois de instalar, reinicie o Claude Code e peça:

> "Crie um documento novo no Onshape, adicione um Part Studio e faça uma
>  placa de fixação de 60×40×8 mm com quatro furos de ø4 mm a 6 mm dos cantos."

O Claude gera a imagem do resultado, mostra a mudança da caixa e repassa os
avisos da regeneração. Se errar o sentido de um extrude, a dica
`BOOLEAN_SUBTRACT_NO_OP` aparece e ele se corrige.

## Guia das skills

Skills que o Claude Code encontra sozinho. O Claude lê o `SKILL.md`, em inglês; o
`SKILL.pt-BR.md` ao lado é a versão em português, para pessoas.

- `skills/onshape/SKILL.md`: **construção de CAD**. Cobre unidades (número puro em mm),
  sistemas de coordenadas (Front é XZ, com o sinal da normal Y trocado), conferência pela
  imagem e pela entidade, disciplina de iteração, quando usar
  `write_featurescript_feature` e as armadilhas (inversão automática do REMOVE em face,
  Variable Studios como elementos separados, remapeamento de ids).

- `skills/vision-decompose/SKILL.md`: **decomposição visual**. Use
  *antes* de construir quando o usuário mandar uma imagem de referência. Leva o agente
  por visão geral → guardar → ampliar cada feature → especificação.
  O resultado é uma árvore de features (tipo, papel, tamanho, posição, face) que o
  usuário revisa antes de gastar turnos na construção. Veja "Fluxo
  recomendado" abaixo.

- `skills/recriar-peca/SKILL.md`: recria uma peça de um CAD público do
  Onshape como peça nova da equipe (lê, propõe, espera aprovação, modela,
  compara).

- `skills/modelar-peca/SKILL.md`: chat de modelagem. O mentor descreve uma
  peça e indica o documento; o Claude pergunta o que falta, mostra o plano,
  espera aprovação, modela e devolve imagens e medidas.

- `skills/comecar/SKILL.md`: primeiro uso. Confere a instalação sem gastar
  chamadas e mostra uma placa de exemplo. `/jarvis-onshape-mcp:comecar`.

- `skills/contexto-equipe/SKILL.md`: o que o Claude já aprendeu trabalhando
  com a equipe: preferências, escolha da ferramenta, erros do Onshape e o que
  foi testado de verdade.

- `skills/padrao-frc/SKILL.md`: padrão de projeto FRC com regras numéricas e
  a fonte de cada uma. `modelar-peca` e `recriar-peca` seguem esse padrão no
  plano e conferem a peça pronta contra o checklist dele.

Você pode carregar qualquer uma numa sessão do Claude, como prompt de sistema, para ter
o mesmo comportamento fora do plugin.

## Fluxo recomendado

O plugin funciona melhor como copiloto do que como piloto automático. Há dois modos:

**Modo A: projeto por texto.** Descreva a peça em texto comum ("um dissipador de
alumínio de 100×60×30 mm com aletas de 1mm a cada 3mm e 4 furos de Ø3.5 nos
cantos") e deixe o Claude construir. Funciona bem: o gargalo não é
executar o CAD, é interpretar a imagem.

**Modo B: imagem de referência.** Mande um desenho, foto, esboço ou
enunciado de competição e peça ao Claude para construir.

1. Chame a skill de decomposição visual: `/skill vision-decompose`.
2. O Claude produz uma árvore de features a partir da imagem.
3. Revise: corrija o que foi lido errado e complete o que a imagem não deixa claro.
4. Diga ao Claude "construa conforme essa especificação". Ele modela seguindo
   a árvore confirmada.

O modo B com uma boa revisão humana supera deixar o Claude fazer
tudo sozinho. Os dados dos testes por trás dessa
recomendação estão em `RESEARCH.md`.

## Ferramentas

Cerca de 60 ferramentas, nestes grupos:

| Grupo | Destaques |
|-------|-----------|
| Documento | `create_document`, `find_part_studios`, `get_elements` |
| Chapa | `generate_plate` (entram furos e nervuras, saem sketches nativos; o desenho não gasta chamada) |
| Correias e correntes | `generate_belts` (entram centros e dentes, saem laços lisos; o desenho não gasta chamada) |
| Tubo | `generate_tube` (entram seção, comprimento e grades de furos, ou espaçadores; saem sketches nativos; o desenho não gasta chamada) |
| Chapa do chassi swerve | `generate_chassis_plate` (entram quadro, espessura, tubos atravessados e furos do meio; cantos do MK4i; o plano não gasta chamada) |
| Conjunto | `generate_set` (placas, tubos e espaçadores de um master sketch só, mais a montagem; o plano não gasta chamada) |
| Sketch | `create_sketch` (várias entidades), além de retângulo / círculo / linha / arco / retângulo arredondado |
| Feature | `create_extrude`, `create_revolve`, `create_thicken`, `create_fillet`, `create_chamfer`, `create_boolean`, `create_linear_pattern`, `create_circular_pattern` |
| Montagem | `add_assembly_instance`, `create_fastened_mate`, `create_slider_mate`, `create_revolute_mate`, `create_cylindrical_mate`, `align_instance_to_face`, `check_assembly_interference`, `check_plan`, `plan_hardware`, `use_template`, `assemble_mechanism` |
| Inspeção | `describe_part_studio`, `list_entities`, `get_body_details`, `get_bounding_box`, `get_mass_properties`, `measure`, `get_face_coordinate_system` |
| Variáveis | `create_variable_studio`, `set_variable`, `get_variables` |
| FeatureScript | `eval_featurescript`, `write_featurescript_feature` |
| Imagem | `render_part_studio_views`, `render_assembly_views`, `crop_image`, `load_local_image`, `compare_to_reference`, `extract_drawing_dimensions` |
| Exportação | `export_part_studio`, `export_assembly` (STL / STEP / GLTF / …) |

O Claude encontra os esquemas completos pelo `ToolSearch`; não há outra
documentação para ler.

## Limites conhecidos

- **Vistas em corte são bloqueadas** pela plataforma do Onshape. A API REST
  não tem esse recurso; só o `Shift+X` da tela funciona.
- `create_fillet` com `variableCenter` hoje esbarra num defeito de referência
  fantasma do lado do Onshape. O raio simples funciona.
- A função padrão `opHelix` é instável em alguns casos; a receita usa
  `opFitSpline` no lugar.

## Desenvolvimento

```
git clone https://github.com/LucasDiegoHD/claude-cad
cd claude-cad
uv sync
export ONSHAPE_API_KEY=...
export ONSHAPE_API_SECRET=...
uv run onshape-mcp         # inicia o servidor MCP em stdio
uv run pytest              # testes
```

Depois de mudar o código do servidor, reconecte no Claude Code com `/mcp`
(e `/reload-plugins` para mudanças em skills). Se as ferramentas ainda mostrarem o
esquema antigo (por exemplo, sem um argumento novo), reinicie a sessão do Claude
Code: o cliente pode guardar os esquemas antigos.

**Idiomas.** O inglês é o principal. Toda página tem uma versão `.pt-BR.md` ao lado, e
toda mensagem do programa usa `say(inglês, português)`, de `onshape_mcp/lang.py`. Mude as duas
versões juntas: `tests/test_languages.py` acusa tradução que falta e número diferente.
As mensagens de commit são em inglês.

## Créditos

A base (cliente REST do Onshape + autenticação HMAC, builders de BTMFeature-134 /
BTMParameterQuantity-147 / BTMIndividualQuery-138 e a
primeira versão das ferramentas MCP por primitiva) veio de um fork do
[hedless/onshape-mcp](https://github.com/hedless/onshape-mcp): obrigado a
hedless por começar o projeto. Tudo o que foi construído em cima
(relato da verdade, visão, descoberta de entidades, Variable Studios paramétricos,
orquestração de FeatureScript, diferença geométrica por feature, as dicas,
o agente iterativo com o Claude Agent SDK e a maior parte das ferramentas
atuais) foi feito aqui. Veja `NOTICE` e `git log` para o histórico completo.

## Licença

MIT. Veja `LICENSE`.
