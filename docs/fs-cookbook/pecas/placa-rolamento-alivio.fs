// Placa do rolamento com alivio de peso novo, em 1/8" de aluminio 6061.
//
// Origem: equipe 2813
// https://cad.onshape.com/documents/c22fd4847bbe4fe499e73a85/w/498d4c5220ee87c319bc82b3/e/7b6a776314302e5af46a683b
// Contorno e posicao dos furos medidos na original; nao usa nem importa a original.
//
// Alivio: 12 recortes, nervura de 3.81 mm, borda de 4.76 mm, raio de canto de 4 mm,
// 6.3 mm de material em volta dos furos e 7.9 mm em volta do rolamento.
// Volume esperado: 24507 mm3. Resistencia nao calculada.
//
// VERIFIED: criada pela API em uma chamada de write_featurescript_feature. Volume de 24507 mm3
// e 66.2 g no Onshape, iguais ao calculado; vista de cima igual ao desenho do plano.
// Campos editados no navegador sem erro. Falta testar: mudar a peca pela API.

FeatureScript 2931;
import(path : "onshape/std/geometry.fs", version : "2931.0");

// Os maximos deixam pelo menos 1 mm de material entre o furo e o recorte ou a borda.
export const ESPESSURA = { (millimeter) : [1, 3.175, 25], (inch) : 0.125 } as LengthBoundSpec;
export const FURO_ROLAMENTO = { (millimeter) : [3, 28.575, 42], (inch) : 1.125 } as LengthBoundSpec;
export const FURO_ESCAREADO = { (millimeter) : [1, 5.105, 11.7], (inch) : 0.201 } as LengthBoundSpec;
export const BOCA_ESCAREADO = { (millimeter) : [1, 10.44, 11.7], (inch) : 0.411 } as LengthBoundSpec;
export const FURO_GRADE = { (millimeter) : [1, 5.105, 15], (inch) : 0.201 } as LengthBoundSpec;

const MEIO_ANGULO_ESCAREADO = 41 * degree;

// Cada item e [x, y, flecha]: um vertice e a altura do arco ate o proximo vertice.
// Flecha 0 = linha reta; positiva = arco a direita de quem anda.
const CONTORNO = [
    [-4.264, 21.812, 0], [-50.402, 12.794, -0.024], [-51.377, 12.7, 0], [-90.255, 12.7, 1.488],
    [-95.335, 7.62, 0], [-95.335, -96.444, 1.488], [-90.255, -101.524, 0], [93.399, -101.524, 2.091],
    [98.232, -94.881, 0], [85.632, -55.917, 0.87], [81.156, -52.412, 0], [59.839, -50.908, -0.562],
    [55.868, -48.499, 0], [18.938, 11.631, 3.964]
];

const RECORTES = [
    [[-21.973, 3.339, 1.393], [-25.927, 7.94, 0], [-50.973, 7.94, 0.917], [-54.902, 4.691, -0.888],
     [-59.52, -1.5, 0.583], [-61.68, -5.052, 0], [-61.68, -7.648, 0.583], [-59.52, -11.2, -0.116],
     [-57.232, -12.903, 0.583], [-53.21, -13.953, 0], [-25.023, -5.508, 0.869], [-22.18, -1.421, -0.128]],
    [[-19.307, -11.008, 0.869], [-23.93, -9.158, 0], [-52.116, -17.603, 0.583], [-54.899, -20.692, -0.892],
     [-59.52, -26.9, 0.583], [-61.68, -30.452, 0], [-61.68, -33.048, 0.583], [-59.52, -36.6, -1.855],
     [-54.971, -46.435, 2.987], [-48.115, -50.026, 0], [-18.609, -17.613, 0.869], [-18.278, -12.644, -0.021]],
    [[-10.876, -19.382, 0.869], [-15.792, -20.177, 0], [-54.501, -62.701, 0.583], [-55.294, -66.782, -0.171],
     [-54.752, -70.204, 0.583], [-52.736, -73.84, 0], [-15.137, -95.265, 1.856], [-9.169, -92.104, 0],
     [-3.906, -25.323, 0.869], [-6.69, -21.194, -0.117]],
    [[-59.52, -77.7, 0.583], [-61.68, -81.252, 0], [-61.68, -92.764, 1.172], [-57.68, -96.764, 0],
     [-35.3, -96.764, 2.976], [-33.32, -89.289, 0], [-54.622, -77.15, 0.583], [-58.778, -77.269, -0.01]],
    [[3.288, -21.98, 0.869], [-0.108, -25.622, 0], [-5.292, -91.414, 2.009], [0.436, -95.329, 0],
     [33.44, -79.372, 0.583], [35.697, -75.881, -0.264], [36.851, -71.752, 0.523], [36.851, -67.796, -1.078],
     [36.696, -59.336, 0.583], [36.423, -55.188, 0], [13.124, -22.006, 0.869], [8.348, -20.598, -0.155]],
    [[35.694, -88.87, 1.866], [29.953, -85.29, 0], [21.943, -89.163, 3.107], [23.684, -96.764, 0],
     [32.313, -96.764, 1.645], [36.12, -91.537, -0.104]],
    [[16.539, -14.846, 0.869], [16.242, -19.817, 0], [39.541, -52.998, 0.583], [43.35, -54.664, -0.121],
     [46.264, -54.755, 2.401], [50.455, -48.738, 0], [26.663, -10.028, 2.027], [19.708, -10.274, -0.175]],
    [[52.217, -67.796, 0.523], [52.217, -71.752, -1.157], [52.217, -80.496, 0.523], [52.217, -84.452, -0.749],
     [52.947, -91.537, 1.645], [56.755, -96.764, 0], [70.906, -96.764, 1.935], [74.444, -90.897, -0.521],
     [73.606, -84.975, 0.523], [72.389, -81.21, -1.156], [69.699, -72.892, 0.523], [68.482, -69.128, -1.044],
     [65.709, -61.266, 1.395], [61.755, -56.66, 0], [57.073, -56.66, 1.494], [53.167, -61.521, -0.589]],
    [[-71.435, -73.915, 0.583], [-74.987, -71.755, 0], [-77.583, -71.755, 0.583], [-81.135, -73.915, -0.415],
     [-84.92, -77.7, 0.583], [-87.08, -81.252, 0], [-87.08, -92.764, 1.172], [-83.08, -96.764, 0],
     [-69.49, -96.764, 1.172], [-65.49, -92.764, 0], [-65.49, -81.252, 0.583], [-67.65, -77.7, -0.415]],
    [[-71.435, 2.285, 0.583], [-74.987, 4.445, 0], [-77.583, 4.445, 0.583], [-81.135, 2.285, -0.415],
     [-84.92, -1.5, 0.583], [-87.08, -5.052, 0], [-87.08, -7.648, 0.583], [-84.92, -11.2, -0.415],
     [-81.135, -14.985, 0.583], [-77.583, -17.145, 0], [-74.987, -17.145, 0.583], [-71.435, -14.985, -0.415],
     [-67.65, -11.2, 0.583], [-65.49, -7.648, 0], [-65.49, -5.052, 0.583], [-67.65, -1.5, -0.415]],
    [[-71.435, -23.115, 0.583], [-74.987, -20.955, 0], [-77.583, -20.955, 0.583], [-81.135, -23.115, -0.415],
     [-84.92, -26.9, 0.583], [-87.08, -30.452, 0], [-87.08, -33.048, 0.583], [-84.92, -36.6, -0.415],
     [-81.135, -40.385, 0.583], [-77.583, -42.545, 0], [-74.987, -42.545, 0.583], [-71.435, -40.385, -0.415],
     [-67.65, -36.6, 0.583], [-65.49, -33.048, 0], [-65.49, -30.452, 0.583], [-67.65, -26.9, -0.415]],
    [[-71.435, -48.515, 0.583], [-74.987, -46.355, 0], [-77.583, -46.355, 0.583], [-81.135, -48.515, -0.415],
     [-84.92, -52.3, 0.583], [-87.08, -55.852, 0], [-87.08, -58.448, 0.583], [-84.92, -62, -0.415],
     [-81.135, -65.785, 0.583], [-77.583, -67.945, 0], [-74.987, -67.945, 0.583], [-71.435, -65.785, -0.415],
     [-67.65, -62, 0.583], [-65.49, -58.448, 0], [-65.49, -55.852, 0.583], [-67.65, -52.3, -0.415]]
];

const CENTROS_ESCAREADOS = [
    [74.447, -62.604], [78.355, -74.687], [82.262, -86.771], [44.534, -63.424],
    [44.534, -76.124], [44.534, -88.824]
];

const CENTROS_GRADE = [
    [-63.585, -69.85], [-63.585, -44.45], [-63.585, -19.05], [-63.585, 6.35],
    [-88.985, -69.85], [-88.985, -44.45], [-88.985, -19.05], [-88.985, 6.35]
];

annotation { "Feature Type Name" : "Placa do rolamento, alivio novo" }
export const placaAlivio = defineFeature(function(context is Context, id is Id, definition is map)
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

        annotation { "Name" : "Alivio de peso", "Default" : true }
        definition.alivio is boolean;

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
        if (definition.alivio)
        {
            for (var i, recorte in RECORTES)
                desenharContorno(sketch, "recorte" ~ i, recorte);
        }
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
        const flecha = vertices[i][2];
        if (flecha == 0)
        {
            skLineSegment(sketch, nome ~ "_" ~ i, { "start" : inicio * millimeter, "end" : fim * millimeter });
        }
        else
        {
            const corda = fim - inicio;
            const meio = (inicio + fim) / 2 + normalize(vector(corda[1], -corda[0])) * flecha;
            skArc(sketch, nome ~ "_" ~ i, { "start" : inicio * millimeter, "mid" : meio * millimeter, "end" : fim * millimeter });
        }
    }
}

function desenharFuros(sketch is Sketch, nome is string, centros is array, diametro is ValueWithUnits)
{
    for (var i, centro in centros)
        skCircle(sketch, nome ~ "_" ~ i, { "center" : vector(centro[0], centro[1]) * millimeter, "radius" : diametro / 2 });
}
