// Roda a logica de docs/fs-cookbook/copiar-peca.fs fora do Onshape: o FeatureScript vira
// JavaScript por troca de texto e as funcoes do Onshape sao imitadas com a placa do piloto.
// Nao prova que o Onshape aceita a sintaxe nem que os campos ocultos funcionam.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const raiz = new URL("../../", import.meta.url);
const ler = p => readFileSync(new URL(p, raiz), "utf8");
const pagina = ler("pagina/copiar-peca.html").match(/<script id="nucleo">([\s\S]*?)<\/script>/)[1];
const { lerTexto } = new Function(pagina + ";return { lerTexto };")();

const js = ler("docs/fs-cookbook/copiar-peca.fs")
  .replace(/^\s*\/\/.*$/gm, "").replace(/^FeatureScript.*$|^import.*$/gm, "")
  .replace(/export const COPIAR_\w+ = .*$/gm, "")
  .replace(/annotation \{ "Feature Type Name"[\s\S]*?^ {4}\}\r?\n {4}\{/m, "const executar = (function(context, id, definition) {")
  .replace(/^export function/gm, "function")
  .replace(/\b(superficie|curva) is (\w+)/g, '($1.tipo == "$2")').replace("if (valor is number)", 'if (typeof valor == "number")')
  .replace(/\)\s+returns \w+/g, ")").replace(/(\w+) is (Context|Id|Query|Plane|Vector|Sketch|ValueWithUnits|map|array|string|number|boolean)\b/g, "$1")
  .replace(/topo\.plano\.origin - base\.plano\.origin/, "sub(topo.plano.origin, base.plano.origin)")
  .replace(/ [*/] (millimeter|degree)( \^ 3)?/g, "").replace(/ ~ /g, " + ").replace(/ \^ /g, " ** ")
  .replace(/for \(var (\w+) in /g, "for (var $1 of ")
  .replace(/id( \+ (?:"\w+"|size\(\w+\)))+/g, m => "[" + m.replace(/ \+ /g, ", ") + "].join('/')")
  .replace("idFuro + ", "idFuro + '/' + ").replace("idFuro + \"cone\"", "idFuro + '/cone'");

const esc = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0);
const sub = (a, b) => a.map((v, i) => v - b[i]);
const vet = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const perto = v => Math.abs(v) < 1e-4;

function onshape(texto) {
  const d = lerTexto(texto), solidos = [], nomes = [];
  const areas = [...texto.matchAll(/\| F\d+ .*/g)].map(m => m[0]);
  d.faces.forEach((f, i) => {
    f.area = +(areas[i].match(/area=(\S+)/) || [])[1];
    f.vertice = (areas[i].match(/vertice=\((.*?)\)/) || ["", ""])[1].split(",").map(Number);
  });
  const local = (q, p) => [esc(sub(p, q.origin), q.x), esc(sub(p, q.origin), vet(q.normal, q.x))];
  const pontos = d.faces.flatMap(f => f.E).flatMap(e => d.arestas[e].pts);
  const s = {
    millimeter: 1, degree: 1, println: e => { throw e; }, sub,
    EntityType: {}, AdjacencyType: {}, BoundingType: {}, BooleanOperationType: {}, VolumeAccuracy: {}, PropertyType: {},
    size: a => a.length, append: (a, v) => [...a, v], makeArray: (n, v) => Array(n).fill(v), join: (a, t) => a.join(t),
    abs: Math.abs, sqrt: Math.sqrt, tan: g => Math.tan(g * Math.PI / 180), dot: esc, vector: (...v) => v,
    sort: (a, f) => [...a].sort(f), mergeMaps: (a, b) => ({ ...a, ...b }), parseJson: JSON.parse,
    roundToPrecision: (v, c) => +v.toFixed(c), regenError: m => new Error(m),
    parallelVectors: (a, b) => perto(Math.abs(esc(a, b)) - 1), perpendicularVectors: (a, b) => perto(esc(a, b)),
    perpendicularVector: n => Math.abs(n[0]) > 0.9 ? [0, 1, 0] : [1, 0, 0],
    plane: (origin, normal, x) => ({ origin, normal, x }), planeToCSys: q => q, worldToPlane: local,
    planeToWorld: (q, p) => q.origin.map((v, i) => v + p[0] * q.x[i] + p[1] * vet(q.normal, q.x)[i]),
    isQueryEmpty: (c, q) => !q, evaluateQuery: (c, q) => q === "peca" ? [q] : q,
    qOwnedByBody: b => b === "peca" ? d.faces : [b], 
    // A descricao omite as bordas de furo das faces planas: aqui elas voltam.
    qAdjacent: f => {
      const listadas = f.E.map(e => d.arestas[e]);
      const tem = p => listadas.some(e => e.tipo === "C" && Math.hypot(e.c[1] - p[1], e.c[2] - p[2]) < 0.006);
      return [...listadas, ...d.furos.flatMap(g => g.centros.filter(p => !tem(p)).map(p => ({ tipo: "C", r: g.d / 2, c: [f.p[0], p[1], p[2]] })))];
    },
    evSurfaceDefinition: (c, { face: f }) => ({ tipo: { PLANO: "Plane", CONE: "Cone", FURO: "Cylinder", RAIO: "Cylinder" }[f.tipo] || "Outra",
      halfAngle: f.angulo, coordSystem: { origin: f.vertice } }),
    evFaceTangentPlane: (c, { face }) => ({ origin: face.p, normal: face.n }),
    evCurveDefinition: (c, { edge: e }) => ({ tipo: e.tipo === "L" ? "Line" : "Circle", radius: e.r, coordSystem: { origin: e.c } }),
    evEdgeTangentLines: (c, { edge: e }) => (e.tipo === "C" ? [0, 0, 0].map(() => e.c) : e.tipo === "L" ? [e.pts[0], e.pts[0], e.pts.at(-1)] : e.pts).map(origin => ({ origin })),
    evBox3d: (c, { cSys }) => { const p = pontos.map(p => cSys ? local(cSys, p) : p), f = g => p[0].map((_, i) => g(...p.map(v => v[i]))); return { minCorner: f(Math.min), maxCorner: f(Math.max) }; },
    evArea: (c, { entities: f }) => f.tipo === "PLANO" ? f.area : 1,
    evVolume: (c, { entities: q }) => q === "peca" ? d.volume : solidos.filter(x => x.id.startsWith(q.replace(/placa$/, ""))).reduce((t, x) => t + x.v, 0),
    evDistance: (c, { side0: [x, y] }) => ({ distance: Math.min(...s.esboco.flatMap(e => e.start ? [e.start, e.mid || e.start] : []).map(p => Math.hypot(p[0] - x, p[1] - y))) }),
    newSketchOnPlane: () => s.esboco = [], skSolve() {}, skCircle: (k, n, m) => k.push(m), skLineSegment: (k, n, m) => k.push(m),
    skArc: (k, n, m) => k.push(m), qSketchRegion: () => 0, qCreatedBy: id => id, qNonCapEntity: () => 0, opBoolean() {}, opDeleteBodies() {},
    setProperty: (c, p) => nomes.push(p.value),
    opExtrude(c, id, m) {
      // Area por Green: cada contorno em mil pedacos de corda; o maior e o de fora.
      const laços = []; let atual;
      for (const e of s.esboco) {
        if (!atual || Math.hypot(...sub(e.start, atual.fim)) > 1e-9) laços.push(atual = { a: 0 });
        atual.fim = e.end;
        const [p, q] = [e.start, e.end]; atual.a += (p[0] * q[1] - p[1] * q[0]) / 2;
        if (e.mid) {
          const corda = sub(q, p), L = Math.hypot(...corda), h = ((e.mid[0] - p[0]) * corda[1] - (e.mid[1] - p[1]) * corda[0]) / L;
          const r = (L * L / 4 + h * h) / (2 * Math.abs(h)), t = 4 * Math.atan(2 * Math.abs(h) / L);
          atual.a += Math.sign(h) * r * r * (t - Math.sin(t)) / 2;
        }
      }
      const areas = laços.map(l => Math.abs(l.a)).sort((a, b) => b - a);
      solidos.push({ id, v: areas.reduce((t, a, i) => i ? t - a : a, 0) * m.endDepth });
      s.furoEsp = m.endDepth;
    },
    fCylinder: (c, id, m) => solidos.push({ id, v: -Math.PI * m.radius ** 2 * s.furoEsp }),
    fCone: (c, id, m) => { const h = m.topCenter[2] - m.bottomCenter[2], a = m.topRadius, b = m.bottomRadius; solidos.push({ id, v: -Math.PI * h * ((a * a + a * b + b * b) / 3 - b * b) }); },
  };
  s.newSketchOnPlane = () => (s.esboco = []);
  s.defineFeature = f => f;
  const fs = new Function(...Object.keys(s), js.replaceAll("0.001 ", "0.006 ").replaceAll("0.001)", "0.006)") + ";return { aoEditarCopia, executar };")(...Object.values(s));
  return { ...fs, solidos, nomes, d };
}
export { js, onshape };

const texto = ler("tests/pagina/placa_original.txt");
const vazia = { peca: "peca", lida: false, dados: "", assinatura: "", recusa: "" };

test("le a placa do piloto, guarda e refaz com o mesmo volume", () => {
  const o = onshape(texto), def = o.aoEditarCopia({}, "f", {}, { ...vazia }, true);
  assert.equal(def.recusa, "");
  assert.ok(Math.abs(def.espessura - 6.35) < 1e-6);
  assert.deepEqual(def.furos.map(f => [f.rotulo, f.diametro, f.temEscareado]), [["A (1x)", 28.575, false], ["B (6x)", 5.105, true], ["C (8x)", 4.039, false]]);
  assert.ok(def.dados.length < 20000, "dados: " + def.dados.length);
  o.solidos.length = 0;
  def.nome = "copia"; def.espessura = 3.175; def.furos[2].diametro = 5.105;
  o.executar({}, "g", def);
  const volume = o.solidos.reduce((t, x) => t + x.v, 0);
  assert.ok(Math.abs(volume / 20897 - 1) < 0.001, "volume " + volume);
  assert.deepEqual(o.nomes, ["copia"]);
  // Reabrir com a mesma peca nao apaga o que a pessoa mudou; sem a original tambem nao.
  assert.equal(o.aoEditarCopia({}, "g", {}, def, false).espessura, 3.175);
  assert.equal(o.aoEditarCopia({}, "g", def, { ...def, peca: undefined }, false).espessura, 3.175);
});

test("erros em portugues", () => {
  const o = onshape(texto), def = o.aoEditarCopia({}, "f", {}, { ...vazia }, true);
  const tenta = m => () => o.executar({}, "g", { ...def, ...m });
  assert.throws(tenta({ espessura: 1 }), /mais fundo que a placa/);
  assert.throws(tenta({ furos: def.furos.map(f => ({ ...f, diametro: f.diametro * 3, boca: 90 })) }), /invadem|encosta|fundo/);
  assert.throws(tenta({ furos: [...def.furos, { letra: "", diametro: 5 }] }), /furos novos/);
  assert.throws(() => o.executar({}, "g", vazia), /Clique na peca/);
});

test("recusa quando o volume nao bate", () => {
  const o = onshape(texto.replace("VOLUME 42715.21", "VOLUME 43715.21"));
  const def = o.aoEditarCopia({}, "f", {}, { ...vazia }, true);
  assert.equal(def.lida, false);
  assert.match(def.recusa, /volume refeito/);
});
