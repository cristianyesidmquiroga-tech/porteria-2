import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const codigo = readFileSync(new URL('../../app/static/js/verificacion.js', import.meta.url), 'utf8');

function cargar(valores) {
  const al = {};
  const nodos = {};
  const nodo = (id) => (nodos[id] ||= {
    id, hijos: null, innerHTML: '',
    addEventListener(ev, fn) { al[`${id}:${ev}`] = fn; },
    replaceChildren(...h) { this.hijos = h; },
  });
  const document = {
    addEventListener(ev, fn) { if (ev === 'DOMContentLoaded') fn(); },
    getElementById: nodo,
    querySelectorAll: () => valores.map((value) => ({ value })),
    createElement: (tag) => ({ tag }),
  };
  vm.runInContext(codigo, vm.createContext({ document, Array }));
  return { al, nodos };
}

test('los equipos marcados viajan como campos ocultos sin pasar por HTML', () => {
  const malo = '1"><img src=x onerror=alert(1)>';
  const { al, nodos } = cargar(['7', malo]);
  for (const lado of ['entrada', 'salida']) {
    al[`form-${lado}:submit`]();
    const caja = nodos[`equipos-${lado}`];
    assert.equal(caja.innerHTML, '');
    assert.deepEqual(caja.hijos.map((c) => [c.tag, c.type, c.name, c.value]), [
      ['input', 'hidden', 'equipos_ids', '7'],
      ['input', 'hidden', 'equipos_ids', malo],
    ]);
  }
});
