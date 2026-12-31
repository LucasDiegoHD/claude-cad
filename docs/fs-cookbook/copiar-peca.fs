// Copiar peca: clique em uma placa plana e receba uma copia editavel, sem copiar texto.
//
// No clique, a logica de edicao le a peca e guarda as medidas em campos ocultos da
// propria feature. A copia e desenhada so com essas medidas: a original pode ser
// suprimida ou apagada depois.
//
// Le: placa plana com furos redondos passantes, com ou sem escareado, e recortes de
// retas e arcos. O resto e recusado. A leitura so vale se a peca refeita tiver o mesmo
// volume e a mesma area da original.
//
// Formato de "dados" (JSON, mm): [contornos, circulos, grupos]
//   contorno: lista de [x, y, flecha]; flecha = altura do arco ate o proximo vertice, 0 = reta
//   circulo:  [x, y, raio]; so quando o contorno de fora e redondo
//   grupo:    [meio angulo do escareado em graus, lista de centros [x, y]]
//
// Sem acentos: ver descrever-peca.fs.
//
// NOT VERIFIED: ainda nao foi executada no Onshape.

FeatureScript 2931;
import(path : "onshape/std/geometry.fs", version : "2931.0");

export const COPIAR_ESPESSURA = { (millimeter) : [0.2, 6.35, 200], (inch) : 0.25 } as LengthBoundSpec;
export const COPIAR_DIAMETRO = { (millimeter) : [0.2, 5, 1000], (inch) : 0.2 } as LengthBoundSpec;

const LETRAS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T"];
// Quanto a ferramenta de corte passa das faces, para nao deixar pelicula.
const FOLGA = 1 * millimeter;

annotation { "Feature Type Name" : "Copiar peca", "Editing Logic Function" : "aoEditarCopia" }
export const copiarPeca = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Peca original", "Filter" : EntityType.BODY && BodyType.SOLID, "MaxNumberOfPicks" : 1 }
        definition.peca is Query;

        annotation { "Name" : "Lida", "UIHint" : UIHint.ALWAYS_HIDDEN }
        definition.lida is boolean;
        annotation { "Name" : "Dados", "UIHint" : UIHint.ALWAYS_HIDDEN }
        definition.dados is string;
        annotation { "Name" : "Assinatura", "UIHint" : UIHint.ALWAYS_HIDDEN }
        definition.assinatura is string;
        annotation { "Name" : "Recusa", "UIHint" : UIHint.ALWAYS_HIDDEN }
        definition.recusa is string;

        if (definition.lida)
        {
            annotation { "Name" : "Espessura" }
            isLength(definition.espessura, COPIAR_ESPESSURA);

            annotation { "Name" : "Furos", "Item name" : "grupo de furos", "Item label template" : "Furos #rotulo", "UIHint" : UIHint.PREVENT_ARRAY_REORDER }
            definition.furos is array;
            for (var furo in definition.furos)
            {
                annotation { "Name" : "Letra", "UIHint" : UIHint.ALWAYS_HIDDEN }
                furo.letra is string;
                annotation { "Name" : "Rotulo", "UIHint" : UIHint.ALWAYS_HIDDEN }
                furo.rotulo is string;
                annotation { "Name" : "Diametro" }
                isLength(furo.diametro, COPIAR_DIAMETRO);
                annotation { "Name" : "Tem escareado", "UIHint" : UIHint.ALWAYS_HIDDEN }
                furo.temEscareado is boolean;
                if (furo.temEscareado)
                {
                    annotation { "Name" : "Escareado" }
                    furo.escareado is boolean;
                    if (furo.escareado)
                    {
                        annotation { "Name" : "Boca do escareado (diametro)" }
                        isLength(furo.boca, COPIAR_DIAMETRO);
                    }
                }
            }

            annotation { "Name" : "Nome da copia", "Default" : "Peca copiada" }
            definition.nome is string;
            annotation { "Name" : "Equipe de origem" }
            definition.equipe is string;
            annotation { "Name" : "Link de origem" }
            definition.link is string;
        }
    }
    {
        if (definition.recusa != "")
            throw regenError(definition.recusa, ["peca"]);
        if (!definition.lida)
            throw regenError("Clique na peca que voce quer copiar.", ["peca"]);

        const copia = construir(context, id, parseJson(definition.dados), definition.espessura, definition.furos);
        setProperty(context, { "entities" : copia, "propertyType" : PropertyType.NAME, "value" : definition.nome });
    });

// Roda a cada mudanca no dialogo. So le a peca quando a selecao muda, para nao apagar
// as medidas que a pessoa trocou.
export function aoEditarCopia(context is Context, id is Id, oldDefinition is map, definition is map, isCreating is boolean) returns map
{
    if (definition.peca == oldDefinition.peca || isQueryEmpty(context, definition.peca))
        return definition;
    const peca = evaluateQuery(context, definition.peca)[0];
    const assinatura = assinar(context, peca);
    if (assinatura == definition.assinatura)
        return definition;

    var leitura = { "erro" : "Nao consegui ler esta peca. Use Descrever peca e envie o texto." };
    try
    {
        leitura = ler(context, peca);
        if (leitura.erro == undefined)
        {
            // O Onshape desfaz esta copia de prova ao sair da funcao.
            const prova = construir(context, id + "prova", parseJson(leitura.dados), leitura.espessura, leitura.furos);
            if (!mesmoTamanho(context, peca, prova))
                leitura = { "erro" : "A peca tem um detalhe que esta feature nao entende: o volume refeito nao bate com o original." };
        }
    }
    catch (erro)
    {
        println(erro);
        leitura = { "erro" : "Nao consegui ler esta peca. Use Descrever peca e envie o texto." };
    }

    definition.assinatura = assinatura;
    definition.lida = leitura.erro == undefined;
    definition.recusa = definition.lida ? "" : leitura.erro;
    if (definition.lida)
    {
        definition.dados = leitura.dados;
        definition.espessura = leitura.espessura;
        definition.furos = leitura.furos;
    }
    return definition;
}

function assinar(context is Context, peca is Query) returns string
{
    const caixa = evBox3d(context, { "topology" : peca, "tight" : false });
    return join([
                numero(evVolume(context, { "entities" : peca }) / millimeter ^ 3, 2),
                numero(caixa.minCorner[0] / millimeter, 2),
                numero(caixa.minCorner[1] / millimeter, 2),
                numero(caixa.minCorner[2] / millimeter, 2)
            ], " ");
}

function mesmoTamanho(context is Context, a is Query, b is Query) returns boolean
{
    const volume = evVolume(context, { "entities" : b, "accuracy" : VolumeAccuracy.HIGH }) / evVolume(context, { "entities" : a, "accuracy" : VolumeAccuracy.HIGH });
    const area = evArea(context, { "entities" : qOwnedByBody(b, EntityType.FACE) }) / evArea(context, { "entities" : qOwnedByBody(a, EntityType.FACE) });
    return abs(volume - 1) < 0.001 && abs(area - 1) < 0.001;
}

// ---------- leitura ----------

function ler(context is Context, peca is Query) returns map
{
    const faces = evaluateQuery(context, qOwnedByBody(peca, EntityType.FACE));
    var planas = [];
    var cones = [];
    var maior = undefined;
    for (var face in faces)
    {
        const superficie = evSurfaceDefinition(context, { "face" : face, "returnBSplinesAsOther" : true });
        if (superficie is Plane)
        {
            const plana = {
                    "face" : face,
                    "plano" : evFaceTangentPlane(context, { "face" : face, "parameter" : vector(0.5, 0.5) }),
                    "area" : evArea(context, { "entities" : face })
                };
            planas = append(planas, plana);
            if (maior == undefined || plana.area > maior.area)
                maior = plana;
        }
        else if (superficie is Cone)
            cones = append(cones, superficie);
        else if (!(superficie is Cylinder))
            return { "erro" : "A peca tem superficies curvas. Esta feature so copia placas planas." };
    }
    if (maior == undefined)
        return { "erro" : "A peca nao e uma placa plana." };

    var tampas = [];
    for (var plana in planas)
    {
        if (parallelVectors(plana.plano.normal, maior.plano.normal))
            tampas = append(tampas, plana);
        else if (!perpendicularVectors(plana.plano.normal, maior.plano.normal))
            return { "erro" : "A peca tem faces inclinadas ou chanfros. Esta feature so copia placas planas." };
    }
    if (size(tampas) != 2 || dot(tampas[0].plano.normal, tampas[1].plano.normal) > 0)
        return { "erro" : "A peca nao e uma placa plana, ou tem rebaixo." };

    const leitura = lerPlaca(context, peca, tampas[0], tampas[1], cones);
    return leitura.virar == true ? lerPlaca(context, peca, tampas[1], tampas[0], cones) : leitura;
}

// O escareado fica sempre na face de cima; se estiver na base, devolve "virar".
function lerPlaca(context is Context, peca is Query, base is map, topo is map, cones is array) returns map
{
    const normal = topo.plano.normal;
    var quadro = plane(base.plano.origin, normal, perpendicularVector(normal));
    const caixa = evBox3d(context, { "topology" : peca, "cSys" : planeToCSys(quadro), "tight" : true });
    quadro.origin = planeToWorld(quadro, vector((caixa.minCorner[0] + caixa.maxCorner[0]) / 2, (caixa.minCorner[1] + caixa.maxCorner[1]) / 2));

    const embaixo = lerContornos(context, base.face, quadro);
    const emcima = lerContornos(context, topo.face, quadro);
    if (embaixo.erro != undefined)
        return embaixo;
    if (emcima.erro != undefined)
        return emcima;
    if (size(embaixo.circulos) != size(emcima.circulos))
        return { "erro" : "A peca tem furo cego." };

    const largura = (caixa.maxCorner[0] - caixa.minCorner[0]) / millimeter;
    const altura = (caixa.maxCorner[1] - caixa.minCorner[1]) / millimeter;
    var redondos = [];
    var grupos = [];
    for (var circulo in embaixo.circulos)
    {
        if (abs(2 * circulo[2] - largura) < 0.001 && abs(2 * circulo[2] - altura) < 0.001)
        {
            redondos = append(redondos, circulo);
            continue;
        }
        const boca = noMesmoCentro(emcima.circulos, circulo);
        if (boca == undefined)
            return { "erro" : "A peca tem furo cego." };
        if (boca[2] < circulo[2] - 0.001)
            return { "virar" : true, "erro" : "A peca tem escareado ou rebaixo nos dois lados." };
        var angulo = 0;
        if (boca[2] > circulo[2] + 0.001)
        {
            for (var cone in cones)
            {
                const eixo = noQuadro(quadro, cone.coordSystem.origin);
                if (distancia(eixo, circulo) < 0.001)
                    angulo = cone.halfAngle / degree;
            }
            if (angulo == 0)
                return { "erro" : "A peca tem furo com rebaixo. Esta feature so copia furo reto ou escareado." };
        }
        grupos = agrupar(grupos, circulo, boca, angulo);
    }
    if (size(grupos) > size(LETRAS))
        return { "erro" : "A peca tem furos de medidas demais." };
    grupos = sort(grupos, function(a, b)
        {
            return b.diametro - a.diametro;
        });

    var furos = [];
    var guardados = [];
    for (var i = 0; i < size(grupos); i += 1)
    {
        const grupo = grupos[i];
        furos = append(furos, {
                    "letra" : LETRAS[i],
                    "rotulo" : LETRAS[i] ~ " (" ~ size(grupo.centros) ~ "x)",
                    "diametro" : grupo.diametro * millimeter,
                    "temEscareado" : grupo.angulo > 0,
                    "escareado" : grupo.angulo > 0,
                    "boca" : grupo.boca * millimeter
                });
        guardados = append(guardados, [grupo.angulo, grupo.centros]);
    }
    return {
            "dados" : paraTexto([embaixo.contornos, redondos, guardados]),
            "espessura" : dot(topo.plano.origin - base.plano.origin, normal),
            "furos" : furos
        };
}

function agrupar(grupos is array, circulo is array, boca is array, angulo is number) returns array
{
    const centro = [circulo[0], circulo[1]];
    for (var i = 0; i < size(grupos); i += 1)
    {
        if (abs(grupos[i].diametro - 2 * circulo[2]) < 0.001 && abs(grupos[i].boca - 2 * boca[2]) < 0.001 && abs(grupos[i].angulo - angulo) < 0.01)
        {
            grupos[i].centros = append(grupos[i].centros, centro);
            return grupos;
        }
    }
    return append(grupos, { "diametro" : 2 * circulo[2], "boca" : 2 * boca[2], "angulo" : angulo, "centros" : [centro] });
}

function noMesmoCentro(circulos is array, procurado is array)
{
    for (var circulo in circulos)
    {
        if (distancia(circulo, procurado) < 0.001)
            return circulo;
    }
    return undefined;
}

// Arestas de uma face, em mm no quadro da placa: circulos inteiros e contornos fechados.
function lerContornos(context is Context, face is Query, quadro is Plane) returns map
{
    var circulos = [];
    var soltas = [];
    for (var aresta in evaluateQuery(context, qAdjacent(face, AdjacencyType.EDGE, EntityType.EDGE)))
    {
        const curva = evCurveDefinition(context, { "edge" : aresta, "returnBSplinesAsOther" : true });
        if (!(curva is Line) && !(curva is Circle))
            return { "erro" : "O contorno tem curvas que nao sao arcos nem retas." };
        const pontos = evEdgeTangentLines(context, { "edge" : aresta, "parameters" : [0, 0.5, 1] });
        const inicio = noQuadro(quadro, pontos[0].origin);
        const fim = noQuadro(quadro, pontos[2].origin);
        if (distancia(inicio, fim) < 0.001)
        {
            const centro = noQuadro(quadro, curva.coordSystem.origin);
            circulos = append(circulos, [centro[0], centro[1], curva.radius / millimeter]);
        }
        else
            soltas = append(soltas, { "inicio" : inicio, "fim" : fim, "flecha" : curva is Circle ? flechaDoArco(inicio, noQuadro(quadro, pontos[1].origin), fim) : 0 });
    }

    var contornos = [];
    var usadas = makeArray(size(soltas), false);
    for (var i = 0; i < size(soltas); i += 1)
    {
        if (usadas[i])
            continue;
        usadas[i] = true;
        var contorno = [[soltas[i].inicio[0], soltas[i].inicio[1], soltas[i].flecha]];
        var ponta = soltas[i].fim;
        while (distancia(ponta, contorno[0]) > 0.001)
        {
            var achou = false;
            for (var j = 0; j < size(soltas) && !achou; j += 1)
            {
                if (usadas[j])
                    continue;
                // Andar a aresta ao contrario troca o lado do arco.
                if (distancia(soltas[j].inicio, ponta) < 0.001)
                {
                    contorno = append(contorno, [ponta[0], ponta[1], soltas[j].flecha]);
                    ponta = soltas[j].fim;
                    achou = true;
                }
                else if (distancia(soltas[j].fim, ponta) < 0.001)
                {
                    contorno = append(contorno, [ponta[0], ponta[1], -soltas[j].flecha]);
                    ponta = soltas[j].inicio;
                    achou = true;
                }
                if (achou)
                    usadas[j] = true;
            }
            if (!achou)
                return { "erro" : "Um contorno da peca nao fecha." };
        }
        contornos = append(contornos, contorno);
    }
    return { "circulos" : circulos, "contornos" : contornos };
}

// Distancia do meio do arco ate a corda; positiva a direita de quem anda.
function flechaDoArco(inicio is array, meio is array, fim is array) returns number
{
    const corda = distancia(inicio, fim);
    return ((meio[0] - inicio[0]) * (fim[1] - inicio[1]) - (meio[1] - inicio[1]) * (fim[0] - inicio[0])) / corda;
}

function noQuadro(quadro is Plane, ponto is Vector) returns array
{
    const local = worldToPlane(quadro, ponto);
    return [local[0] / millimeter, local[1] / millimeter];
}

function distancia(a is array, b is array) returns number
{
    return sqrt((a[0] - b[0]) ^ 2 + (a[1] - b[1]) ^ 2);
}

function numero(valor is number, casas is number) returns string
{
    return "" ~ (roundToPrecision(valor, casas) + 0); // + 0 troca -0 por 0
}

function paraTexto(valor) returns string
{
    if (valor is number)
        return numero(valor, 6);
    var partes = [];
    for (var item in valor)
        partes = append(partes, paraTexto(item));
    return "[" ~ join(partes, ",") ~ "]";
}

// ---------- construcao ----------

function construir(context is Context, id is Id, dados is array, espessura is ValueWithUnits, furos is array) returns Query
{
    const sketch = newSketchOnPlane(context, id + "contorno", {
                "sketchPlane" : plane(vector(0, 0, 0) * millimeter, vector(0, 0, 1), vector(1, 0, 0))
            });
    for (var i = 0; i < size(dados[0]); i += 1)
        desenharContorno(sketch, "contorno" ~ i, dados[0][i]);
    for (var i = 0; i < size(dados[1]); i += 1)
        skCircle(sketch, "circulo" ~ i, { "center" : vector(dados[1][i][0], dados[1][i][1]) * millimeter, "radius" : dados[1][i][2] * millimeter });
    skSolve(sketch);
    opExtrude(context, id + "placa", {
                "entities" : qSketchRegion(id + "contorno", true),
                "direction" : vector(0, 0, 1),
                "endBound" : BoundingType.BLIND,
                "endDepth" : espessura
            });
    const placa = qCreatedBy(id + "placa", EntityType.BODY);
    const lados = qNonCapEntity(id + "placa", EntityType.FACE);

    var feitos = [];
    for (var i = 0; i < size(furos); i += 1)
    {
        const furo = furos[i];
        const grupo = grupoDaLetra(dados[2], furo.letra);
        if (grupo == undefined)
            throw regenError("Esta feature ainda nao cria furos novos. Remova o grupo que voce adicionou.", ["furos"]);
        const escareado = furo.temEscareado && furo.escareado;
        var fundo = 0 * millimeter;
        if (escareado)
        {
            fundo = (furo.boca - furo.diametro) / 2 / tan(grupo[0] * degree);
            if (fundo <= 0 * millimeter)
                throw regenError("Furos " ~ furo.letra ~ ": a boca do escareado precisa ser maior que o furo.", ["furos"]);
            if (fundo >= espessura)
                throw regenError("Furos " ~ furo.letra ~ ": o escareado e mais fundo que a placa. Aumente a espessura, reduza a boca ou desligue o escareado.", ["espessura", "furos"]);
        }
        const raio = (escareado ? furo.boca : furo.diametro) / 2;
        for (var centro in grupo[1])
        {
            const x = centro[0] * millimeter;
            const y = centro[1] * millimeter;
            const livre = evDistance(context, { "side0" : vector(x, y, espessura / 2), "side1" : lados }).distance;
            if (raio > livre - 0.01 * millimeter)
                throw regenError("Furos " ~ furo.letra ~ ": invadem um recorte ou a borda da placa.", ["furos"]);
            for (var feito in feitos)
            {
                if (distancia(feito.centro, centro) * millimeter < feito.raio + raio + 0.01 * millimeter)
                    throw regenError("Furos " ~ furo.letra ~ " e " ~ feito.letra ~ ": um furo encosta no outro.", ["furos"]);
            }
            const idFuro = id + "furos" + size(feitos);
            fCylinder(context, idFuro + "reto", {
                        "bottomCenter" : vector(x, y, -FOLGA),
                        "topCenter" : vector(x, y, espessura + FOLGA),
                        "radius" : furo.diametro / 2
                    });
            if (escareado)
            {
                fCone(context, idFuro + "cone", {
                            "bottomCenter" : vector(x, y, espessura - fundo),
                            "topCenter" : vector(x, y, espessura),
                            "bottomRadius" : furo.diametro / 2,
                            "topRadius" : furo.boca / 2
                        });
            }
            feitos = append(feitos, { "letra" : furo.letra, "centro" : centro, "raio" : raio });
        }
    }
    if (size(feitos) > 0)
    {
        opBoolean(context, id + "furar", {
                    "tools" : qCreatedBy(id + "furos", EntityType.BODY),
                    "targets" : placa,
                    "operationType" : BooleanOperationType.SUBTRACTION
                });
    }
    opDeleteBodies(context, id + "limpar", { "entities" : qCreatedBy(id + "contorno", EntityType.BODY) });
    return placa;
}

function grupoDaLetra(grupos is array, letra is string)
{
    for (var i = 0; i < size(grupos); i += 1)
    {
        if (LETRAS[i] == letra)
            return grupos[i];
    }
    return undefined;
}

function desenharContorno(sketch is Sketch, nome is string, vertices is array)
{
    const total = size(vertices);
    for (var i = 0; i < total; i += 1)
    {
        const inicio = vertices[i];
        const fim = vertices[(i + 1) % total];
        const pontas = { "start" : vector(inicio[0], inicio[1]) * millimeter, "end" : vector(fim[0], fim[1]) * millimeter };
        if (inicio[2] == 0)
        {
            skLineSegment(sketch, nome ~ "_" ~ i, pontas);
        }
        else
        {
            const corda = distancia(inicio, fim);
            const meio = vector((inicio[0] + fim[0]) / 2 + (fim[1] - inicio[1]) / corda * inicio[2],
                        (inicio[1] + fim[1]) / 2 - (fim[0] - inicio[0]) / corda * inicio[2]);
            skArc(sketch, nome ~ "_" ~ i, mergeMaps(pontas, { "mid" : meio * millimeter }));
        }
    }
}
