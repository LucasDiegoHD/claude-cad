// Testa o núcleo de pagina/copiar-peca.html. Uso: node --test tests/pagina/
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const raiz = new URL("../../", import.meta.url), ler = p => readFileSync(new URL(p, raiz), "utf8").replace(/\r\n/g, "\n");
const html = ler("pagina/copiar-peca.html");
const nucleo = html.match(/<script id="nucleo">([\s\S]*?)<\/script>/)[1];
const P = new Function(nucleo + "; return { lerTexto, lerMedida, interpretar, quantidades, aplicar, avisos, gerarFS, conferir, desenhar, limites, Recusa };")();
const original = ler("tests/pagina/placa_original.txt"), pronta = ler("tests/pagina/placa_pronta_5715.txt");
const info = { nome: "Peça \"teste\"", equipe: "2813", link: "https://exemplo/a", material: { fs: "Aluminum - 6061", dens: 2.7 } };
const perto = (a, b, t) => assert.ok(Math.abs(a - b) <= t, `${a} x ${b}`);

// ---- descrição sintética de tubo, no formato de descrever-peca.fs ----
function tuboTexto({ W = 50.8, H = 25.4, w = 3.175, L = 300, furos = [], rasgo = null, giro = null, raio = 0 }) {
  const G = giro || (p => p), G0 = G([0, 0, 0]), dirG = v => { const a = G(v); return a.map((c, i) => c - G0[i]); };
  const f = (x, c) => String(Math.round(x * 10 ** c) / 10 ** c + 0), pt = p => "(" + G(p).map(x => f(x, 3)).join() + ")", dr = v => "(" + dirG(v).map(x => f(x, 5)).join() + ")";
  const E = [], F = [], aresta = t => E.push(t), linha = (a, b) => aresta(`L ${pt(a)} ${pt(b)}`), arco = (a, m, b, c, r) => aresta(`A ${pt(a)} ${pt(m)} ${pt(b)} c=${pt(c)} r=${f(r, 3)}`);
  const anel = (a, b, r) => { // retângulo com cantos: lista de segmentos 2D
    const s = [], q = Math.SQRT1_2 * r, cs = [[a, b, 1, 1], [-a, b, -1, 1], [-a, -b, -1, -1], [a, -b, 1, -1]];
    cs.forEach(([x, y, i, j], k) => {
      const [X, Y, I, J] = cs[(k + 1) % 4], hor = k % 2 === 0;
      const ini = hor ? [x - i * r, y] : [x, y - j * r], fim = hor ? [X - I * r, Y] : [X, Y - J * r];
      s.push({ a: ini, b: fim, n: hor ? [0, j] : [i, 0] });
      if (r) { const c = [X - I * r, Y - J * r]; s.push({ a: fim, b: hor ? [X, Y - J * r] : [X - I * r, Y], m: [c[0] + I * q, c[1] + J * q], c }); }
    });
    return s;
  };
  const aneis = [[anel(W / 2, H / 2, raio), 1], [anel(W / 2 - w, H / 2 - w, 0), -1]], pontas = [[], []], c3 = (p, z) => [...p, z];
  for (const [segs, s] of aneis) for (const g of segs) {
    const es = [0, L].map((z, i) => { const n = g.c ? arco(c3(g.a, z), c3(g.m, z), c3(g.b, z), c3(g.c, z), raio) : linha(c3(g.a, z), c3(g.b, z)); pontas[i].push(n); return n; });
    es.push(linha(c3(g.a, 0), c3(g.a, L)), linha(c3(g.b, 0), c3(g.b, L)));
    if (g.c) { F.push(`RAIO externo r=${raio} c=${pt(c3(g.c, 0))} dir=${dr([0, 0, 1])} comp=${L} cobertura=25% E=${es}`); continue; }
    if (rasgo && g.n[1] === 1) { // oblongo na parede de cima, com pontas de 180 graus
      const { z, c, r } = rasgo, y = s > 0 ? g.a[1] : g.a[1], P3 = (x, zz) => [x, y, zz];
      es.push(linha(P3(-r, z), P3(-r, z + c)), arco(P3(-r, z + c), P3(0, z + c + r), P3(r, z + c), P3(0, z + c), r), linha(P3(r, z + c), P3(r, z)), arco(P3(r, z), P3(0, z - r), P3(-r, z), P3(0, z), r));
    }
    F.push(`PLANO p=${pt([(g.a[0] + g.b[0]) / 2, (g.a[1] + g.b[1]) / 2, L / 2])} n=${dr([...g.n.map(v => v * s), 0])} area=1 E=${es}`);
  }
  F.push(`PLANO p=${pt([W / 2 - w / 2, 0, 0])} n=${dr([0, 0, -1])} area=1 E=${pontas[0]}`, `PLANO p=${pt([W / 2 - w / 2, 0, L])} n=${dr([0, 0, 1])} area=1 E=${pontas[1]}`);
  let vol = (W * H - (4 - Math.PI) * raio ** 2 - (W - 2 * w) * (H - 2 * w)) * L, area = 2 * vol / L + (2 * (W + H) - 8 * raio + 2 * Math.PI * raio + 2 * (W + H - 4 * w)) * L;
  // Furo pelas duas paredes: o Descrever dá uma linha FURO para cada parede, no mesmo sentido.
  const FU = furos.flatMap(({ x, z, d }) => [-H / 2, H / 2 - w].map(y => { vol -= Math.PI * d * d / 4 * w; area += Math.PI * d * w - Math.PI * d * d / 2; return `FURO n=1 d=${d} dir=${dr([0, 1, 0])} prof=${w} PASSANTE nivel=0 c=${pt([x, y, z])}`; }));
  if (rasgo) { const { c, r } = rasgo, a = 2 * r * c + Math.PI * r * r; vol -= a * w; area += (2 * c + 2 * Math.PI * r) * w - 2 * a; F.push(`RAIO interno r=${r} c=${pt([0, H / 2 - w, 0])} dir=${dr([0, 1, 0])} comp=${w} cobertura=50% E=`); }
  const corpo = ["NOME tubo", "EQUIPE 1", "LINK x", "CAIXA min=(0,0,0) max=(1,1,1) tam=(1,1,1)", `VOLUME ${f(vol, 2)} mm3 AREA ${f(area, 2)} mm2`, ...FU, ...F.map((t, i) => `F${i + 1} ${t}`), ...E.map((t, i) => `E${i + 1} ${t}`), `RESUMO faces=1 arestas_listadas=${E.length} bordas_de_furo=0 sem_descricao_exata=0`, "NAO LIDO: material"];
  const N = corpo.length + 2;
  return { vol, texto: [`PECA v1 mm total=${N}`, ...corpo, `FIM ${N}`].map((t, i) => String(i + 1).padStart(3, "0") + "| " + t).join("\n") };
}
const doisFuros = [{ x: 12.7, z: 25.4, d: 5.105 }, { x: -12.7, z: 150, d: 5.105 }];

// ---- lê de volta os dados do FeatureScript gerado ----
const constante = (fs, n) => JSON.parse(fs.match(new RegExp(`const ${n} = (\\[[\\s\\S]*?\\n?\\]);`))[1]);
function fsValido(fs) {
  const codigo = fs.replace(/^\s*\/\/.*/gm, "").replace(/"(?:\\.|[^"\\])*"/g, '""');
  assert.match(fs, /^[\x00-\x7f]*$/);
  assert.doesNotMatch(fs, /undefined|NaN|\[object/);
  for (const [a, b] of ["()", "[]", "{}"]) assert.equal(codigo.split(a).length, codigo.split(b).length, a);
  for (const [, id] of codigo.matchAll(/isLength\(definition\.\w+, (\w+)\)/g)) assert.match(fs, new RegExp(`export const ${id} = `));
  for (const [, a, b, c] of fs.matchAll(/\(millimeter\) : \[([\d.]+), ([\d.]+), ([\d.]+)\]/g)) assert.ok(+a <= +b && +b <= +c, `${a} ${b} ${c}`);
}

test("Descrever peca na página é igual ao do repositório", () => {
  assert.equal(html.match(/id="descrever">\n([\s\S]*?)<\/script>/)[1], ler("docs/fs-cookbook/descrever-peca.fs"));
});

test("placa do piloto: medidas, volume e código", () => {
  const d = P.lerTexto(original), m = P.interpretar(d);
  assert.equal(m.tipo, "placa"); assert.equal(m.comp, 6.35); assert.equal(m.secao.length, 17);
  assert.deepEqual(m.grupos.map(g => [g.pos.length, g.d, g.esc && g.esc.boca]), [[1, 28.575, null], [6, 5.105, 10.44], [8, 4.039, null]]);
  perto(P.quantidades(m).volume / d.volume, 1, 1e-4); perto(P.quantidades(m).area / d.area, 1, 1e-4);
  const n = P.aplicar(m, { comp: 3.175, furos: { C: { d: 5.105 } } });
  perto(P.quantidades(n).volume, 20897.6, 3);
  assert.deepEqual(P.avisos(n).map(a => a.erro), [false]); // escareado quase da espessura da placa
  const fs = P.gerarFS(n, info); fsValido(fs);
  // Mesmos vértices do arquivo que já rodou no Onshape.
  const antigo = constante(ler("docs/fs-cookbook/pecas/placa-rolamento.fs"), "CONTORNO"), agora = constante(fs, "CONTORNOS")[0];
  for (const p of antigo) assert.ok(agora.some(q => Math.hypot(p[0] - q[0], p[1] - q[1]) < 0.002), String(p));
  assert.match(P.desenhar(n), /data-g="C"/);
});

test("conferência acha a espessura errada e aprova a certa", () => {
  const m = P.interpretar(P.lerTexto(original));
  const plano = c => P.aplicar(m, { comp: c, furos: { C: { d: 5.105 } } });
  assert.deepEqual(P.conferir(pronta, plano(3.175)).filter(i => !i.ok).map(i => i.nome), ["Espessura", "Volume"]);
  assert.deepEqual(P.conferir(pronta, plano(5.715)).filter(i => !i.ok), []);
  assert.deepEqual(P.conferir(pronta, P.aplicar(m, { comp: 5.715 })).filter(i => !i.ok).map(i => i.nome).includes("Furos C"), true);
});

test("texto cortado, repetido ou sem começo", () => {
  const l = original.trim().split("\n");
  assert.throws(() => P.lerTexto(l.slice(0, 400).join("\n")), /incompleto/);
  assert.throws(() => P.lerTexto(l.filter((_, i) => i !== 99).join("\n")), /a partir da 100/);
  assert.throws(() => P.lerTexto(l.slice(1).join("\n")), /001/);
  assert.equal(P.lerTexto(original + "\n" + l.slice(0, 50).join("\n")).furos.length, 3);
});

const c = Math.cos(0.4), s = Math.sin(0.4), c2 = Math.cos(1.1), s2 = Math.sin(1.1);
const giros = { alinhado: null, deitado: ([x, y, z]) => [z + 100, x - 30, y + 5], inclinado: ([x, y, z]) => { const a = c * x - s * y, b = s * x + c * y; return [c2 * a + s2 * z + 300, b - 200, -s2 * a + c2 * z + 80]; }, girado: ([x, y, z]) => [c * x - s * y, s * x + c * y, z] };
for (const [nome, giro] of Object.entries(giros)) for (const raio of [0, 1.5]) test(`tubo ${nome}, canto ${raio}`, () => {
  const { texto, vol } = tuboTexto({ furos: doisFuros, giro, raio }), m = P.interpretar(P.lerTexto(texto));
  assert.equal(m.tipo, "tubo"); perto(m.comp, 300, 0.01); perto(m.parede, 3.175, 0.005);
  assert.deepEqual(m.grupos.map(g => [g.d, g.pos.length, g.lateral]), [[5.105, 4, true]]);
  assert.deepEqual(P.avisos(m).filter(a => a.erro), []);
  const fino = P.aplicar(m, { parede: 1.5875, comp: 200 });
  perto(P.quantidades(fino).volume, tuboTexto({ furos: doisFuros, raio, w: 1.5875, L: 200 }).vol, 15);
  fsValido(P.gerarFS(fino, info)); P.desenhar(fino);
});

test("tubo pronto na posição da feature passa na conferência", () => {
  const o = { furos: doisFuros, rasgo: { z: 80, c: 30, r: 4 } }, m = P.interpretar(P.lerTexto(tuboTexto(o).texto));
  assert.equal(m.rasgos.length, 1);
  const curto = P.aplicar(m, { comp: 200, parede: 1.5875 });
  assert.deepEqual(P.conferir(tuboTexto({ ...o, L: 200, w: 1.5875 }).texto, curto).filter(i => !i.ok), []);
  assert.deepEqual(P.conferir(tuboTexto(o).texto, curto).filter(i => !i.ok).map(i => i.nome), ["Comprimento", "Parede", "Contorno e recortes", "Volume"]);
  const fs = P.gerarFS(m, info); fsValido(fs); assert.match(fs, /RECORTES/);
  perto(Math.max(...constante(fs, "RECORTES")[0][2].map(p => p[2])), 4, 0.001); // meia-volta de raio 4
});

test("avisa o que não cabe", () => {
  const m = P.interpretar(P.lerTexto(tuboTexto({ furos: doisFuros }).texto));
  assert.ok(P.avisos(P.aplicar(m, { comp: 140 })).some(a => a.erro));
  assert.ok(P.avisos(P.aplicar(m, { furos: { A: { d: 24 } } })).some(a => a.erro));
  const p = P.interpretar(P.lerTexto(original));
  assert.ok(P.avisos(P.aplicar(p, { comp: 3 })).some(a => /mais que a espessura/.test(a.texto)));
  assert.ok(P.avisos(P.aplicar(p, { furos: { C: { d: 12 } } })).some(a => /invadem/.test(a.texto)));
});

test("recusa o que não entende", () => {
  const troca = (a, b) => () => P.interpretar(P.lerTexto(original.replace(a, b)));
  assert.throws(troca("VOLUME 42715.21", "VOLUME 42000"), P.Recusa);
  assert.throws(troca("F1 RAIO externo", "F1 TORO"), /curvas/);
  assert.throws(troca("d=4.039 dir=(1,0,0) prof=6.35 PASSANTE", "d=4.039 dir=(1,0,0) prof=3 CEGO"), /cego/);
});

test("medidas digitadas", () => {
  for (const [t, v] of [["3,175", 3.175], ["3.175 mm", 3.175], ["1/8 in", 3.175], ["1/8", 3.175], ["1 1/8 pol", 28.575], ["0.25\"", 6.35], ["2 cm", 20]]) assert.equal(P.lerMedida(t), v, t);
  for (const t of ["", "abc", "0", "-3", "1/0", "3 5"]) assert.ok(Number.isNaN(P.lerMedida(t)), t);
});
