// Placa do rolamento, versao da equipe em 1/8" de aluminio 6061.
//
// Origem: equipe 2813
// https://cad.onshape.com/documents/c22fd4847bbe4fe499e73a85/w/498d4c5220ee87c319bc82b3/e/7b6a776314302e5af46a683b
// Modelada do zero a partir das medidas da peca original; nao usa nem importa a original.
//
// Mudancas: espessura de 6.35 para 3.175 mm; 8 furos da grade de 4.039 para 5.105 mm.
// Centro do rolamento na origem; escareado na face de cima. Medidas em milimetros.
//
// Com 3.175 mm, o escareado deixa so 0.1 mm de parede reta. Desligue "Escareado" se a
// cabeca do parafuso nao precisar ficar rente.
//
// Sem acentos: ver descrever-peca.fs.
//
// VERIFIED: rodou no Onshape, tambem em um documento sem a peca original. Contorno e
// recortes a menos de 0.01 mm da original; espessura editavel (testada com 5.715 e 3.125 mm)
// e ligada a uma variavel do Variable Studio com #espessura.
// Falta testar: mudar os diametros, desligar o escareado e as mensagens de erro.

FeatureScript 2931;
import(path : "onshape/std/geometry.fs", version : "2931.0");

// Os maximos deixam pelo menos 1 mm de material entre o furo e o recorte ou a borda.
export const ESPESSURA = { (millimeter) : [1, 3.175, 25], (inch) : 0.125 } as LengthBoundSpec;
export const FURO_ROLAMENTO = { (millimeter) : [3, 28.575, 33.5], (inch) : 1.125 } as LengthBoundSpec;
export const FURO_ESCAREADO = { (millimeter) : [1, 5.105, 12.2], (inch) : 0.201 } as LengthBoundSpec;
export const BOCA_ESCAREADO = { (millimeter) : [1, 10.44, 12.2], (inch) : 0.411 } as LengthBoundSpec;
export const FURO_GRADE = { (millimeter) : [1, 5.105, 9.6], (inch) : 0.201 } as LengthBoundSpec;

const MEIO_ANGULO_ESCAREADO = 41 * degree;

// Cada item e [x, y, raio]: um vertice e o raio do arco ate o proximo vertice.
// Raio 0 = linha reta; positivo = arco anti-horario; negativo = horario.
const CONTORNO = [
    [18.938, 11.631, 22.225], [-4.264, 21.812, 0], [-50.402, 12.794, -5.08], [-51.377, 12.7, 0],
    [-90.255, 12.7, 5.08], [-95.335, 7.62, 0], [-95.335, -96.444, 5.08], [-90.255, -101.524, 0],
    [93.399, -101.524, 5.08], [98.232, -94.881, 0], [85.632, -55.917, 5.08], [81.156, -52.412, 0],
    [59.839, -50.908, -5.08], [55.868, -48.499, 0]
];

const RECORTES = [
    [[-12.074, -13.052, 17.78], [-3.399, -17.452, -2.381], [-1.474, -19.737, 0], [-0.36, -70.632, -2.381],
     [-3.823, -72.805, 0], [-56.364, -45.996, -2.381], [-56.646, -41.923, 0], [-15.055, -12.849, -2.381]],
    [[-61.68, -49.959, 5.829], [-59.544, -48.651, 0], [-3.207, -77.397, 0], [-61.68, -96.972, 0],
     [-61.68, -75.359, 5.829], [-61.68, -64.341, 0]],
    [[37.484, -62.396, -7.125], [38.251, -60.065, 2.381], [38.1, -57.575, 0], [9.762, -17.217, 2.381],
     [6.89, -16.391, -17.78], [4.159, -17.287, 2.381], [2.335, -19.654, 0], [3.479, -71.903, 2.381],
     [6.615, -74.109, 0], [35.884, -64.311, 2.381]],
    [[-17.663, -2.035, 17.78], [-16.405, -6.856, -2.381], [-17.238, -9.726, 0], [-57.934, -38.176, -2.381],
     [-61.68, -36.224, 0], [-61.68, -26.053, -2.381], [-60.542, -24.022, 5.829], [-60.542, -14.078, -2.381],
     [-61.68, -12.047, 0], [-61.68, -0.653, -2.381], [-60.542, 1.378, 5.829], [-58.94, 2.828, -2.381],
     [-56.806, 3.759, 0], [-19.792, 0.062, -2.381]],
    [[43.509, -56.373, -7.125], [45.536, -56.37, 2.381], [47.824, -55.374, 0], [51.077, -50.709, 2.381],
     [51.152, -48.101, 0], [22.088, -0.778, 2.381], [17.69, -1.785, -17.78], [13.077, -12.046, 2.381],
     [12.88, -15.028, 0], [41.218, -55.385, 2.381]],
    [[-68.557, -72.893, 5.829], [-66.628, -74.822, -2.381], [-65.49, -76.853, 0], [-65.49, -95.333, -2.381],
     [-67.871, -97.714, 0], [-89.144, -97.714, -2.381], [-91.525, -95.333, 0], [-91.525, -78.059, -2.381],
     [-89.098, -75.678, 5.829], [-84.013, -72.893, -2.381], [-81.982, -71.755, 0], [-70.588, -71.755, -2.381]],
    [[-68.557, -47.493, 5.829], [-66.628, -49.422, -2.381], [-65.49, -51.453, 0], [-65.49, -62.847, -2.381],
     [-66.628, -64.878, 5.829], [-68.557, -66.807, -2.381], [-70.588, -67.945, 0], [-81.982, -67.945, -2.381],
     [-84.013, -66.807, 5.829], [-85.942, -64.878, -2.381], [-87.08, -62.847, 0], [-87.08, -51.453, -2.381],
     [-85.942, -49.422, 5.829], [-84.013, -47.493, -2.381], [-81.982, -46.355, 0], [-70.588, -46.355, -2.381]],
    [[-66.628, -14.078, 5.829], [-68.557, -16.007, -2.381], [-70.588, -17.145, 0], [-81.982, -17.145, -2.381],
     [-84.013, -16.007, 5.829], [-85.942, -14.078, -2.381], [-87.08, -12.047, 0], [-87.08, -0.653, -2.381],
     [-85.942, 1.378, 5.829], [-84.013, 3.307, -2.381], [-81.982, 4.445, 0], [-70.588, 4.445, -2.381],
     [-68.557, 3.307, 5.829], [-66.628, 1.378, -2.381], [-65.49, -0.653, 0], [-65.49, -12.047, -2.381]],
    [[-66.628, -39.478, 5.829], [-68.557, -41.407, -2.381], [-70.588, -42.545, 0], [-81.982, -42.545, -2.381],
     [-84.013, -41.407, 5.829], [-85.942, -39.478, -2.381], [-87.08, -37.447, 0], [-87.08, -26.053, -2.381],
     [-85.942, -24.022, 5.829], [-84.013, -22.093, -2.381], [-81.982, -20.955, 0], [-70.588, -20.955, -2.381],
     [-68.557, -22.093, 5.829], [-66.628, -24.022, -2.381], [-65.49, -26.053, 0], [-65.49, -37.447, -2.381]],
    [[-2.585, -97.714, 2.381], [-0.204, -95.333, 0], [-0.204, -83.718, 2.381], [-3.341, -81.46, 0],
     [-38.035, -93.074, 2.381], [-37.279, -97.714, 0]],
    [[39.232, -80.883, -7.125], [38.783, -71.918, 2.381], [36.105, -68.255, 0], [11.989, -76.328, 2.381],
     [11.663, -80.707, 0], [34.018, -92.114, 2.381], [37.464, -89.7, -7.125], [39.232, -84.064, 2.381]],
    [[74.775, -80.847, -7.125], [71.321, -75.822, 2.381], [67.118, -74.704, 0], [51.657, -93.836, 2.381],
     [53.509, -97.714, 0], [78.131, -97.714, 2.381], [79.166, -93.188, -7.125], [75.753, -83.874, 2.381]],
    [[3.606, -95.333, 2.381], [5.988, -97.714, 0], [26.704, -97.714, 2.381], [27.786, -93.211, 0],
     [7.07, -82.641, 2.381], [3.606, -84.762, 0]],
    [[-13.292, 11.81, 17.78], [-16.912, 5.488, -2.381], [-19.414, 3.853, 0], [-40.971, 6.006, -2.381],
     [-41.191, 10.713, 0], [-15.528, 15.728, -2.381]],
    [[49.836, -71.364, -7.125], [49.836, -80.883, 2.381], [49.836, -84.064, -7.125], [50.312, -84.654, 2.381],
     [54.095, -84.758, 0], [67.12, -68.64, 2.381], [65.202, -64.763, 0], [53.068, -65.096, 2.381],
     [50.979, -66.461, -7.125], [49.836, -68.183, 2.381]],
    [[59.571, -54.708, -8.89], [56.124, -53.743, 2.381], [53.08, -54.497, 0], [50.956, -57.544, 2.381],
     [52.974, -61.287, 0], [65.913, -60.932, 2.381], [68.002, -59.567, -7.125], [68.4, -58.835, 2.381],
     [66.547, -55.201, 0]]
];

const CENTROS_ESCAREADOS = [
    [74.447, -62.604], [78.355, -74.687], [82.262, -86.771], [44.534, -63.424],
    [44.534, -76.124], [44.534, -88.824]
];

const CENTROS_GRADE = [
    [-63.585, -69.85], [-63.585, -44.45], [-63.585, -19.05], [-63.585, 6.35],
    [-88.985, -69.85], [-88.985, -44.45], [-88.985, -19.05], [-88.985, 6.35]
];

annotation { "Feature Type Name" : "Placa do rolamento" }
export const placaRolamento = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Espessura" }
        isLength(definition.espessura, ESPESSURA);

        annotation { "Name" : "Furo do rolamento (diametro)" }
        isLength(definition.furoRolamento, FURO_ROLAMENTO);

        annotation { "Name" : "Furos da grade (diametro)" }
        isLength(definition.furoGrade, FURO_GRADE);

        annotation { "Name" : "Furos de parafuso (diametro)" }
        isLength(definition.furoEscareado, FURO_ESCAREADO);

        annotation { "Name" : "Escareado", "Default" : true }
        definition.escareado is boolean;

        if (definition.escareado)
        {
            annotation { "Name" : "Boca do escareado (diametro)" }
            isLength(definition.bocaEscareado, BOCA_ESCAREADO);
        }

        annotation { "Name" : "Equipe de origem", "Default" : "2813" }
        definition.equipe is string;

        annotation { "Name" : "Link de origem", "Default" : "https://cad.onshape.com/documents/c22fd4847bbe4fe499e73a85/w/498d4c5220ee87c319bc82b3/e/7b6a776314302e5af46a683b" }
        definition.link is string;
    }
    {
        const topo = definition.espessura;
        var profundidade = 0 * millimeter;
        if (definition.escareado)
        {
            profundidade = (definition.bocaEscareado - definition.furoEscareado) / 2 / tan(MEIO_ANGULO_ESCAREADO);
            if (profundidade <= 0 * millimeter)
                throw regenError("A boca do escareado precisa ser maior que o furo.", ["bocaEscareado", "furoEscareado"]);
            if (profundidade >= topo)
                throw regenError("O escareado e mais fundo que a placa. Aumente a espessura, reduza a boca ou desligue o escareado.", ["espessura", "bocaEscareado"]);
        }

        const sketch = newSketchOnPlane(context, id + "contorno", {
                    "sketchPlane" : plane(vector(0, 0, 0) * millimeter, vector(0, 0, 1), vector(1, 0, 0))
                });
        desenharContorno(sketch, "externo", CONTORNO);
        for (var i, recorte in RECORTES)
            desenharContorno(sketch, "recorte" ~ i, recorte);
        desenharFuros(sketch, "rolamento", [[0, 0]], definition.furoRolamento);
        desenharFuros(sketch, "parafuso", CENTROS_ESCAREADOS, definition.furoEscareado);
        desenharFuros(sketch, "grade", CENTROS_GRADE, definition.furoGrade);
        skSolve(sketch);

        opExtrude(context, id + "placa", {
                    "entities" : qSketchRegion(id + "contorno", true),
                    "direction" : vector(0, 0, 1),
                    "endBound" : BoundingType.BLIND,
                    "endDepth" : topo
                });
        const placa = qCreatedBy(id + "placa", EntityType.BODY);

        if (definition.escareado)
        {
            for (var i, centro in CENTROS_ESCAREADOS)
            {
                fCone(context, id + "cones" + i, {
                            "topCenter" : vector(centro[0] * millimeter, centro[1] * millimeter, topo),
                            "bottomCenter" : vector(centro[0] * millimeter, centro[1] * millimeter, topo - profundidade),
                            "topRadius" : definition.bocaEscareado / 2,
                            "bottomRadius" : definition.furoEscareado / 2
                        });
            }
            opBoolean(context, id + "escarear", {
                        "tools" : qCreatedBy(id + "cones", EntityType.BODY),
                        "targets" : placa,
                        "operationType" : BooleanOperationType.SUBTRACTION
                    });
        }

        opDeleteBodies(context, id + "limpar", { "entities" : qCreatedBy(id + "contorno", EntityType.BODY) });

        setProperty(context, { "entities" : placa, "propertyType" : PropertyType.NAME, "value" : "Placa do rolamento" });
        setProperty(context, { "entities" : placa, "propertyType" : PropertyType.MATERIAL,
                    "value" : material("Aluminum - 6061", 2.7 * gram / centimeter ^ 3) });
    });

function desenharContorno(sketch is Sketch, nome is string, vertices is array)
{
    const total = size(vertices);
    for (var i = 0; i < total; i += 1)
    {
        const inicio = vector(vertices[i][0], vertices[i][1]);
        const proximo = vertices[(i + 1) % total];
        const fim = vector(proximo[0], proximo[1]);
        const raio = vertices[i][2];
        if (raio == 0)
        {
            skLineSegment(sketch, nome ~ "_" ~ i, { "start" : inicio * millimeter, "end" : fim * millimeter });
        }
        else
        {
            const corda = fim - inicio;
            const flecha = abs(raio) - sqrt(raio ^ 2 - squaredNorm(corda) / 4);
            const lado = raio > 0 ? 1 : -1;
            const meio = (inicio + fim) / 2 + normalize(vector(corda[1], -corda[0])) * flecha * lado;
            skArc(sketch, nome ~ "_" ~ i, { "start" : inicio * millimeter, "mid" : meio * millimeter, "end" : fim * millimeter });
        }
    }
}

function desenharFuros(sketch is Sketch, nome is string, centros is array, diametro is ValueWithUnits)
{
    for (var i, centro in centros)
        skCircle(sketch, nome ~ "_" ~ i, { "center" : vector(centro[0], centro[1]) * millimeter, "radius" : diametro / 2 });
}
