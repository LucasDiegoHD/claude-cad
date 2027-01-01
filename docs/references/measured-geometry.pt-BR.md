[English](measured-geometry.md) | **Português**

# Geometria medida em seis robôs

Fonte: [FRCDesignApp](https://github.com/frcdesign/FRCDesignApp/tree/HEAD/robots), licença MIT,
pasta `robots`, lida em 01/01/2027. São reconstruções do FRCDesign a partir do CAD das equipes: a
medida pode diferir do robô real. Nenhum arquivo foi copiado para este repositório.

Como foi medido: caixa de cada peça em STEP, levada à posição dela na montagem. Polegadas, centro do
robô na origem, z a partir do chão. Os lados são de fora a fora.

## Quadro

| Robô | Quadro (x por y) | Módulo | Tubo lateral | Tubo da frente | Início do tubo | z do tubo |
|---|---|---|---|---|---|---|
| 2056, 2025 | 27.5 x 31.5 | MK4i | 1x3, 23.0 | 1x3, 19.0 | 4.25 | 0.75 a 3.75 |
| 2910, 2025 | 26 x 28 | MK4i com kit baixo | 1x2, 19.5 | 1x2, 17.5 | 4.25 | 0.88 a 2.88 |
| 1778, 2025 | 29 x 29 | MK4i | 1x2 e 1x1 em cima, 20.5 | igual | 4.25 | 0.75 a 3.75 |
| 1678, 2022 | 26 x 26 | MK4i | 1x2, 17.5 | igual | 4.25 | 1.75 a 3.75 |
| 1678, 2023 | 26 x 26 | MK4i | 1x2, 17.5 | igual | 4.25 | 1.75 a 3.75 |
| 359, 2026 | 28 x 26 | MK5n | 1x2, 17.5 | 1x2, 19.5 | 4.25 | 1.75 a 3.75 |

Travessas de face a face: 24.0 em quadro de 26 (1678 e 359) e 26.0 em quadro de 28 (2910).

## Elevador

| Medida | 1778 | 2056 |
|---|---|---|
| Base da torre | tubo 2x2 de 11.25, da face do tubo lateral para dentro | tubo 2x2 de 5.12, igual |
| Torre | 1x2, 36 de altura, face de dentro em x = 6.0 | 2x2, 38 de altura, face de dentro em x = 6.5 |
| Estágio, de fora | 5.75 (folga de 0.25) | 6.25 (folga de 0.25) |
| Carro, de fora | 4.5 dentro de 4.75 (folga de 0.25) | não medido |
| Escora | 1x1, de z = 3.7 a 27.5 | 1x1, de z = 6.6 a 25.8 |
| Gusset da base | 1/8, 7.2 x 6.75, nas duas faces | não medido |

## Torre do pivô

- 2910: torre de tubo 1x2 em x = 4 a 5, em cima do tubo interno do chassi, que ocupa a mesma faixa.
  Placas da redução de 1/4 em 3.75 a 4 e em 5 a 5.25. Há um tubo inclinado na frente e outro atrás.
- 1678, 2023: poste 1x1 sobre o tubo de trás e escora 1x1 até a travessa do meio.

## Braço e intake

- 1678, 2023: tubos 1x2 lado a lado. Faces em 4.25, 3.75, 2.75 e 2.25: folga de 0.5 por lado.
- 1778: suporte do pivô em x = 14.5 a 14.75, por fora do quadro de 14.5. Lateral do braço com reforço
  até 13.96: folga de 0.54. Eixo sextavado de 1/2.

## Furos

Duas escolas, as duas em robôs fortes: grade completa, com cerca de 8 furos por polegada de tubo (1778
e 1678), e só os furos usados, cerca de 1 a 3 por polegada (2056, 2910 e 359). A equipe prefere a segunda.

## O que não foi medido

Solda, torque, rigidez, tolerância e motivo de cada escolha. A parede dos tubos não entra na tabela:
a estimativa pelo volume erra em tubo muito furado.

## Conferência do swerve contra robôs reais

113 peças da 1778 e da 1678 perto dos cantos foram comparadas com o espaço do MK4i. Nenhuma entra no
giro da roda. Com a forma real da caixa e dos motores, 3 peças da 1678 de 2022 ainda acusam motor. Por
isso o motor só gera aviso. Placas, caixa, anel, encoder e giro da roda não acusaram nenhuma peça:
ali a conferência recusa.
