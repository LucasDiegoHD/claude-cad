// Descrever peca: imprime a geometria de uma peca em texto, para colar no chat.
//
// Nao altera a peca. Unidades: milimetros. Uso: docs/public-part-step-by-step.pt-BR.md
//
// Formato, uma linha por item:
//   NNN| texto     linhas numeradas; a primeira diz o total e a ultima e "FIM total"
//   F1 PLANO       face plana: p = ponto, n = normal para fora, E = arestas do contorno
//   FURO           cilindro interno completo: c = centro na boca, dir = sentido do furo
//   PINO / RAIO    cilindro externo completo / cilindro parcial (canto, rasgo)
//   E1 L           linha: inicio, fim
//   E1 A           arco: inicio, meio, fim, centro, raio
//   E1 C           circulo: centro, raio, normal
//   E1 X, OUTRA    curva ou superficie que este texto nao descreve com exatidao
//   +              continuacao da linha anterior
//
// O FeatureScript nao deixa uma feature ler nome nem material da peca
// (getProperty), por isso o nome e um campo e o material precisa ser informado.
//
// Sem acentos: com cedilha nos nomes das anotacoes o Onshape recusou a feature com
// "nonconforming feature function".
//
// VERIFIED: numa placa de 198 faces e 531 arestas, as 727 linhas foram copiadas sem
// corte. Os contornos refeitos do texto deram o volume com 0,001% de diferenca.

FeatureScript 2931;
import(path : "onshape/std/geometry.fs", version : "2931.0");

annotation { "Feature Type Name" : "Descrever peca" }
export const descreverPeca = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Peca", "Filter" : EntityType.BODY && BodyType.SOLID, "MaxNumberOfPicks" : 1 }
        definition.peca is Query;
        annotation { "Name" : "Nome da peca" }
        definition.nome is string;
        annotation { "Name" : "Equipe de origem" }
        definition.equipe is string;
        annotation { "Name" : "Link de origem" }
        definition.link is string;
    }
    {
        if (isQueryEmpty(context, definition.peca))
        {
            throw regenError("Selecione uma peca solida.", ["peca"]);
        }
        const linhas = descrever(context, definition);
        const total = size(linhas) + 2;
        println(numerada(1, "PECA v1 mm total=" ~ total));
        for (var i = 0; i < size(linhas); i += 1)
        {
            println(numerada(i + 2, linhas[i]));
        }
        println(numerada(total, "FIM " ~ total));
    });

function descrever(context is Context, definition is map) returns array
{
    const peca = definition.peca;
    const faces = evaluateQuery(context, qOwnedByBody(peca, EntityType.FACE));
    const caixa = evBox3d(context, { "topology" : peca, "tight" : true });
    const volume = evVolume(context, { "entities" : peca, "accuracy" : VolumeAccuracy.HIGH });
    const area = evArea(context, { "entities" : qOwnedByBody(peca, EntityType.FACE) });

    var linhas = [
        "NOME " ~ definition.nome,
        "EQUIPE " ~ definition.equipe,
        "LINK " ~ definition.link,
        "CAIXA min=" ~ ponto(caixa.minCorner) ~ " max=" ~ ponto(caixa.maxCorner) ~ " tam=" ~ ponto(caixa.maxCorner - caixa.minCorner),
        "VOLUME " ~ num(volume / millimeter ^ 3, 2) ~ " mm3 AREA " ~ num(area / millimeter ^ 2, 2) ~ " mm2"
    ];

    // Um furo pode vir dividido em varias faces; as faces do mesmo cilindro viram um grupo.
    var cilindros = {};
    var chaves = [];
    var demais = [];
    for (var i = 0; i < size(faces); i += 1)
    {
        const superficie = evSurfaceDefinition(context, { "face" : faces[i], "returnBSplinesAsOther" : true });
        if (superficie is Cylinder)
        {
            const novo = lerCilindro(context, faces[i], superficie);
            if (cilindros[novo.chave] == undefined)
            {
                cilindros[novo.chave] = novo;
                chaves = append(chaves, novo.chave);
            }
            else
            {
                cilindros[novo.chave].area = cilindros[novo.chave].area + novo.area;
                cilindros[novo.chave].faces = concatenateArrays([cilindros[novo.chave].faces, novo.faces]);
            }
        }
        else
        {
            demais = append(demais, { "face" : faces[i], "superficie" : superficie });
        }
    }

    // As bordas circulares de um furo ja estao na linha FURO e ficam fora da lista de arestas.
    var bordasDeFuro = {};
    var furos = {};
    var chavesFuro = [];
    var outrosCilindros = [];
    for (var i = 0; i < size(chaves); i += 1)
    {
        const cilindro = cilindros[chaves[i]];
        const cobertura = cilindro.area / (2 * PI * cilindro.raio * cilindro.comprimento);
        if (cilindro.interno && cobertura > 0.999)
        {
            const furo = lerFuro(context, peca, cilindro);
            if (furos[furo.texto] == undefined)
            {
                furos[furo.texto] = [];
                chavesFuro = append(chavesFuro, furo.texto);
            }
            furos[furo.texto] = append(furos[furo.texto], ponto(furo.boca));
            const bordas = evaluateQuery(context, qAdjacent(qUnion(cilindro.faces), AdjacencyType.EDGE, EntityType.EDGE));
            for (var j = 0; j < size(bordas); j += 1)
            {
                if (circuloFechado(context, bordas[j]))
                {
                    bordasDeFuro[bordas[j]] = true;
                }
            }
        }
        else
        {
            outrosCilindros = append(outrosCilindros, mergeMaps(cilindro, { "cobertura" : cobertura }));
        }
    }

    for (var i = 0; i < size(chavesFuro); i += 1)
    {
        const centros = furos[chavesFuro[i]];
        linhas = lista(linhas, "FURO n=" ~ size(centros) ~ " " ~ chavesFuro[i] ~ " c=", centros, 4);
    }

    // Arestas numeradas uma vez; cada face cita os numeros do seu contorno.
    var numeroDaAresta = {};
    var arestas = [];
    var naoDescritas = 0;
    var textosDeFace = [];
    for (var i = 0; i < size(outrosCilindros); i += 1)
    {
        const cilindro = outrosCilindros[i];
        const completo = cilindro.cobertura > 0.999;
        textosDeFace = append(textosDeFace, {
                    "texto" : (completo ? "PINO" : (cilindro.interno ? "RAIO interno" : "RAIO externo"))
                        ~ " r=" ~ mm(cilindro.raio) ~ " c=" ~ ponto(cilindro.inicio) ~ " dir=" ~ direcao(cilindro.eixo)
                        ~ " comp=" ~ mm(cilindro.comprimento) ~ (completo ? "" : " cobertura=" ~ num(cilindro.cobertura * 100, 1) ~ "%"),
                    "faces" : qUnion(cilindro.faces)
                });
    }
    for (var i = 0; i < size(demais); i += 1)
    {
        const texto = textoDaFace(context, demais[i].face, demais[i].superficie);
        if (texto.exata == false)
        {
            naoDescritas += 1;
        }
        textosDeFace = append(textosDeFace, { "texto" : texto.texto, "faces" : demais[i].face });
    }
    for (var i = 0; i < size(textosDeFace); i += 1)
    {
        const contorno = evaluateQuery(context, qAdjacent(textosDeFace[i].faces, AdjacencyType.EDGE, EntityType.EDGE));
        var numeros = [];
        var bordas = 0;
        for (var j = 0; j < size(contorno); j += 1)
        {
            if (bordasDeFuro[contorno[j]] == true)
            {
                bordas += 1;
                continue;
            }
            if (numeroDaAresta[contorno[j]] == undefined)
            {
                arestas = append(arestas, contorno[j]);
                numeroDaAresta[contorno[j]] = size(arestas);
            }
            numeros = append(numeros, "" ~ numeroDaAresta[contorno[j]]);
        }
        linhas = lista(linhas, "F" ~ (i + 1) ~ " " ~ textosDeFace[i].texto
                ~ (bordas > 0 ? " bordas_de_furo=" ~ bordas : "") ~ " E=", numeros, 20);
    }
    for (var i = 0; i < size(arestas); i += 1)
    {
        const texto = textoDaAresta(context, arestas[i]);
        if (texto.exata == false)
        {
            naoDescritas += 1;
        }
        linhas = append(linhas, "E" ~ (i + 1) ~ " " ~ texto.texto);
    }

    linhas = append(linhas, "RESUMO faces=" ~ size(faces) ~ " arestas_listadas=" ~ size(arestas)
            ~ " bordas_de_furo=" ~ size(bordasDeFuro) ~ " sem_descricao_exata=" ~ naoDescritas);
    return append(linhas, "NAO LIDO: material, tolerancias, roscas, acabamento, sketches e variaveis");
}

function lerCilindro(context is Context, face is Query, superficie is Cylinder) returns map
{
    const eixo = sentidoPadrao(superficie.coordSystem.zAxis);
    const reta = line(superficie.coordSystem.origin, eixo);
    // Ponto do eixo mais perto da origem: igual para todas as faces do mesmo cilindro.
    const base = project(reta, vector(0, 0, 0) * meter);
    const faixa = evBox3d(context, {
                "topology" : face,
                "cSys" : coordSystem(base, perpendicularVector(eixo), eixo),
                "tight" : true
            });
    const inicio = base + eixo * faixa.minCorner[2];
    const comprimento = faixa.maxCorner[2] - faixa.minCorner[2];
    // Normal para fora do material: se aponta para o eixo, o cilindro e um vazio.
    const tangente = evFaceTangentPlane(context, { "face" : face, "parameter" : vector(0.5, 0.5) });
    const interno = dot(tangente.normal, tangente.origin - project(reta, tangente.origin)) < 0 * meter;
    return {
            "chave" : join([mm(superficie.radius), ponto(inicio), direcao(eixo), mm(comprimento), "" ~ interno], "|"),
            "raio" : superficie.radius,
            "eixo" : eixo,
            "inicio" : inicio,
            "comprimento" : comprimento,
            "interno" : interno,
            "area" : evArea(context, { "entities" : face }),
            "faces" : [face]
        };
}

function lerFuro(context is Context, peca is Query, cilindro is map) returns map
{
    const fechadoNoFim = temFundo(context, peca, cilindro, cilindro.eixo);
    const fechadoNoInicio = temFundo(context, peca, cilindro, -cilindro.eixo);
    // Furo cego: a boca e o lado aberto.
    const inverter = fechadoNoInicio && !fechadoNoFim;
    const boca = inverter ? cilindro.inicio + cilindro.eixo * cilindro.comprimento : cilindro.inicio;
    const sentido = inverter ? -cilindro.eixo : cilindro.eixo;
    return {
            "boca" : boca,
            "texto" : "d=" ~ mm(2 * cilindro.raio) ~ " dir=" ~ direcao(sentido) ~ " prof=" ~ mm(cilindro.comprimento)
                ~ (fechadoNoInicio || fechadoNoFim ? " CEGO" : " PASSANTE") ~ " nivel=" ~ mm(dot(boca, sentido))
        };
}

// Material no eixo logo depois da ponta. A folga de um raio cobre o cone da broca.
function temFundo(context is Context, peca is Query, cilindro is map, sentido is Vector) returns boolean
{
    const meio = cilindro.inicio + cilindro.eixo * (cilindro.comprimento / 2);
    const batidas = evRaycast(context, { "entities" : peca, "ray" : line(meio, sentido), "closest" : true });
    return size(batidas) > 0 && batidas[0].distance < cilindro.comprimento / 2 + cilindro.raio;
}

function textoDaFace(context is Context, face is Query, superficie is map) returns map
{
    const area = " area=" ~ num(evArea(context, { "entities" : face }) / millimeter ^ 2, 2);
    if (superficie is Plane)
    {
        const tangente = evFaceTangentPlane(context, { "face" : face, "parameter" : vector(0.5, 0.5) });
        return { "exata" : true, "texto" : "PLANO p=" ~ ponto(tangente.origin) ~ " n=" ~ direcao(tangente.normal) ~ area };
    }
    if (superficie is Cone)
    {
        return { "exata" : true, "texto" : "CONE vertice=" ~ ponto(superficie.coordSystem.origin) ~ " dir=" ~ direcao(superficie.coordSystem.zAxis)
                    ~ " meio_angulo=" ~ num(superficie.halfAngle / degree, 3) ~ area };
    }
    if (superficie is Sphere)
    {
        return { "exata" : true, "texto" : "ESFERA c=" ~ ponto(superficie.coordSystem.origin) ~ " r=" ~ mm(superficie.radius) ~ area };
    }
    if (superficie is Torus)
    {
        return { "exata" : true, "texto" : "TORO c=" ~ ponto(superficie.coordSystem.origin) ~ " dir=" ~ direcao(superficie.coordSystem.zAxis)
                    ~ " R=" ~ mm(superficie.radius) ~ " r=" ~ mm(superficie.minorRadius) ~ area };
    }
    return { "exata" : false, "texto" : "OUTRA tipo=" ~ superficie.surfaceType ~ area };
}

function textoDaAresta(context is Context, aresta is Query) returns map
{
    const curva = evCurveDefinition(context, { "edge" : aresta, "returnBSplinesAsOther" : true });
    const retas = evEdgeTangentLines(context, { "edge" : aresta, "parameters" : [0, 0.25, 0.5, 0.75, 1] });
    const inicio = ponto(retas[0].origin);
    const meio = ponto(retas[2].origin);
    const fim = ponto(retas[4].origin);
    if (curva is Line)
    {
        return { "exata" : true, "texto" : "L " ~ inicio ~ " " ~ fim };
    }
    if (curva is Circle)
    {
        const dados = " c=" ~ ponto(curva.coordSystem.origin) ~ " r=" ~ mm(curva.radius);
        if (inicio == fim)
        {
            return { "exata" : true, "texto" : "C" ~ dados ~ " n=" ~ direcao(sentidoPadrao(curva.coordSystem.zAxis)) };
        }
        return { "exata" : true, "texto" : "A " ~ inicio ~ " " ~ meio ~ " " ~ fim ~ dados };
    }
    return { "exata" : false, "texto" : "X " ~ join([inicio, ponto(retas[1].origin), meio, ponto(retas[3].origin), fim], " ")
                ~ " comp=" ~ mm(evLength(context, { "entities" : aresta })) };
}

function circuloFechado(context is Context, aresta is Query) returns boolean
{
    if (!(evCurveDefinition(context, { "edge" : aresta, "returnBSplinesAsOther" : true }) is Circle))
    {
        return false;
    }
    const pontas = evEdgeTangentLines(context, { "edge" : aresta, "parameters" : [0, 1] });
    return ponto(pontas[0].origin) == ponto(pontas[1].origin);
}

// O mesmo eixo pode vir nos dois sentidos; a primeira componente nao nula fica positiva.
function sentidoPadrao(eixo is Vector) returns Vector
{
    for (var i = 0; i < 3; i += 1)
    {
        if (abs(eixo[i]) > 1e-6)
        {
            return eixo[i] < 0 ? -eixo : eixo;
        }
    }
    return eixo;
}

function lista(linhas is array, inicio is string, itens is array, porLinha is number) returns array
{
    var texto = inicio;
    for (var i = 0; i < size(itens); i += 1)
    {
        if (i > 0 && i % porLinha == 0)
        {
            linhas = append(linhas, texto);
            texto = "+ ";
        }
        texto = texto ~ (i % porLinha == 0 ? "" : ",") ~ itens[i];
    }
    return append(linhas, texto);
}

function num(valor is number, casas is number) returns string
{
    return "" ~ (roundToPrecision(valor, casas) + 0); // + 0 troca -0 por 0
}

function mm(valor is ValueWithUnits) returns string
{
    return num(valor / millimeter, 3);
}

function ponto(p is Vector) returns string
{
    return "(" ~ mm(p[0]) ~ "," ~ mm(p[1]) ~ "," ~ mm(p[2]) ~ ")";
}

function direcao(d is Vector) returns string
{
    return "(" ~ num(d[0], 5) ~ "," ~ num(d[1], 5) ~ "," ~ num(d[2], 5) ~ ")";
}

function numerada(numero is number, texto is string) returns string
{
    const zeros = numero < 10 ? "00" : (numero < 100 ? "0" : "");
    return zeros ~ numero ~ "| " ~ texto;
}
