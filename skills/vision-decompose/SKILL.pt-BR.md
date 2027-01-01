---
name: vision-decompose
description: Olhar uma imagem de referência de engenharia (desenho, vista iso, foto) e produzir uma decomposição estruturada em features ANTES de construir qualquer coisa no Onshape. A saída é uma árvore de features que o usuário revisa e a etapa de modelagem executa. Use sempre que o usuário mandar uma imagem de referência e pedir para modelar. Dispense se ele já descreveu a peça em texto.
---

[English](SKILL.md) | **Português**

# Decomposição visual de CAD — descreva antes de construir

Quando o usuário manda uma imagem de referência e pede para
construir, seu primeiro trabalho NÃO é chamar `create_document`. É produzir uma
árvore de features rigorosa e estruturada, que o usuário possa conferir e a etapa
de modelagem possa executar.

Por que isso importa: a parte difícil é passar da imagem ao CAD, não do
CAD ao CAD. Se você olhar por cima e já construir, vai ler features
errado (ressalto → bolso, contorno de pílula complexo → retângulo arredondado, cotas
perdidas) e gastar muitas voltas corrigindo erros que 30 segundos de
atenção teriam evitado. Uma boa decomposição torna a construção
simples: mostre ao usuário, receba uma confirmação ou
correção rápida e construa com segurança.

## O que você tem

- A imagem ou as imagens de referência: desenho cotado, vista iso ou de vários
  lados, foto ou esboço à mão. O que o usuário tiver mandado.
- `mcp__onshape__load_local_image(imagePath)`: guarda uma imagem (em geral
  a referência do usuário, no disco) na resolução original.
- `mcp__onshape__crop_image(imageId, x1, y1, x2, y2)`: amplia uma região
  de qualquer imagem guardada. Os recortes podem ser recarregados; use à
  vontade para ler texto pequeno ou contar features.

## O que você produz

Uma única resposta estruturada, exatamente neste formato:

```
## VISÃO GERAL
Uma frase: o que É esta peça? (suporte / placa / flange / carcaça / etc.)

## ENVELOPE
Dimensões gerais aproximadas em mm, se as cotas permitirem ler. Diga cada
eixo: comprimento_X × largura_Y × altura_Z. Se não der para ler, escreva "DESCONHECIDO":
a etapa de modelagem precisará de um padrão razoável ou de perguntar ao usuário.

## ÁRVORE DE FEATURES

F1: <nome curto>
  tipo: placa-base | ressalto | furo-passante | furo-cego | bolso | rasgo | fillet | chanfro | rebaixo | escareado | shell | nervura | conicidade | rosca | outro
  papel: primária | secundária | subtrativa | cosmética
  tamanho: mm aproximados (diâmetro, comprimento×largura, raio, etc.)
  posição: fração do envelope OU relativa a outra feature
  face: em que face da peça (cima / baixo / frente / trás / esquerda / direita / face-+Z-da-F3 / etc.)
  orientação: direção do eixo (ex.: "eixo ao longo de +Z")
  quantidade: 1 se única, N se padrão (ex.: 4 para furos nos 4 cantos)
  fonte_da_cota: cota_do_desenho | deduzida_da_imagem
  notas: algo fora do comum: tolerância, acabamento, restrição especial

F2: ...
...

## RELAÇÕES
Que features cortam quais, e quais são repetição de quais.
Liste uma por linha: "F4 (furo-passante) é cortada EM F1 (placa-base)."
Essencial: quando o contorno de uma feature *deriva* da silhueta de
outra (ex.: "o bolso interno segue o contorno de pílula menos os dois
furos, deslocado 10 mm para dentro"), diga isso com clareza. Contorno derivado é a
maior fonte de feature mal lida ao passar de uma imagem ao CAD.

## DÚVIDAS
Tudo de que você não teve certeza. Seja explícito: liste o que o
usuário deve confirmar antes de você começar a construir.
```

Depois da resposta estruturada, **confirme rápido com o usuário**:
"Isso corresponde ao que você queria? Alguma correção antes de eu começar a
construir?" O usuário sabe mais do que a imagem mostra: deixe-o corrigir
sua leitura antes de gastar turnos construindo errado.

## Pense em voz alta

Antes de toda chamada que não seja trivial (crop_image, load_local_image), escreva
um plano curto (1-3 frases, em texto comum) dizendo **POR QUE** e
**O QUE ESPERA VER**. Exemplo:

> *"Vou recortar o quadrante superior esquerdo do desenho: é onde costumam
> ficar as cotas do círculo principal de parafusos nas folhas ASME.
> Espero ver duas cotas Ø."*

Quem acompanha usa essas linhas para seguir o seu
raciocínio. Não deixe que só o JSON das chamadas apareça.

Depois de cada recorte, diga também em 1-2 frases **o que você viu de fato** antes
de seguir. Se o recorte não mostrou o esperado, diga qual foi a surpresa:
é uma informação valiosa.

## Como trabalhar

Passos obrigatórios, nesta ordem:

1. **Visão geral.** Olhe as imagens por ~5 segundos. Escreva a visão geral
   em UMA FRASE. Ainda não liste features.
2. **Guardar e contar.** Para cada imagem de referência, chame
   `load_local_image(imagePath=<path>)` e obtenha um image_id.
   Percorra a imagem inteira procurando features distintas. Conte mentalmente.
   Se contou ≤ 3 features numa peça que ocupa quase todo o quadro, está
   faltando algo: peças de engenharia não triviais têm 6–12+ features distintas.
3. **Recortar e descrever cada feature.** Para cada feature contada, use
   `crop_image(imageId=<id>, x1,y1,x2,y2)` para ampliar a região na resolução
   original. Diga o que vê no recorte:
   - forma (furo circular, bolso retangular, rebaixo sextavado, fillet)
   - tamanho estimado (leia a cota, se houver; senão, fração do envelope)
   - posição e orientação
   - papel (soma, corta ou é cosmética?)
4. **Trate o desenho com cuidado, se houver um.** Nas cotas:
   recorte cada uma, leia o número na resolução original e anote
   a que feature ela se aplica. `Ø25` é diâmetro 25, `R3`
   é raio 3, e o prefixo `4X` quer dizer "esta cota vale para 4 iguais".
5. **Confira a cobertura.** Antes de fechar, pergunte: a minha árvore cobre
   toda região distinta da silhueta da peça? Olhe a visão geral mais
   uma vez. Se houver uma feature que você vê e não listou, acrescente.
6. **Entregue a resposta estruturada.** Sem preâmbulo nem raciocínio, só as
   seções acima preenchidas.

## Fique no escopo

Nesta fase, use só `load_local_image`
e `crop_image` (além de ler arquivos). Ainda não chame ferramentas de construção:
termine a descrição e passe à modelagem só quando o
usuário confirmar.

## Erros comuns a evitar

- **Olhar por cima.** "Vejo uma placa com alguns furos." Isso não serve.
  Conte os furos. Meça. Diga onde estão em relação às bordas.
- **Misturar features.** "Furo retangular" e "bolso retangular com
  um furo passante no fundo" são coisas diferentes. Distinga.
- **Esquecer o lado de trás.** Desenhos isométricos costumam mostrar features da
  face escondida com linhas tracejadas. Procure-as.
- **Confundir ressalto com bolso.** Um cilindro para fora é
  ressalto (soma). Um furo cilíndrico para dentro é bolso ou furo cego
  (corta). Acerte o sentido.
- **Contorno simplificado.** Um bolso que segue uma silhueta
  complexa (pílula, estrela, osso) costuma ser lido como "retângulo arredondado".
  Veja se a borda do bolso é o deslocamento da silhueta de outra
  feature antes de declarar a forma.
- **Tratar texto da legenda como cota.** Números perto da legenda (como
  "2012", "Rev D", escala "1:1") não são medidas da peça. Exclua-os.
- **Adivinhar tamanhos que estão no desenho.** Se a cota diz `35.2`,
  essa é a medida. Não estime pelos pixels.

## Tamanho e qualidade

Orçamento: 15–25 turnos no total. Há tempo para recortar várias regiões. Sem
pressa e sem enrolar.

Padrão de qualidade: um projetista de CAD competente, lendo só a sua saída
(sem as imagens), deve conseguir construir a peça. Se faltar
tamanho, posição ou papel de uma feature, o agente seguinte vai
adivinhar, e pode errar. Seja específico.
