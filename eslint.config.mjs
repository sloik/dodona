import fs from 'node:fs';
import path from 'node:path';

// Static analysis of the second kernel's JavaScript, run by .github/workflows/lint.yml with the
// ESLint dependency lock under .github/eslint (decision 0037). This is ESLint's recommended
// rule set with two changes:
// - an unused name bound by `catch` is allowed: the kernel catches to turn any failure into a refusal;
// - no-control-regex is off: the kernel's input checks match control characters on purpose;
const node = Object.fromEntries([
  'require',
  'module',
  'exports',
  'process',
  'Buffer',
  'console',
  '__dirname',
  '__filename',
  'TextDecoder',
  'TextEncoder',
  'URL',
  'performance',
  'queueMicrotask',
  'structuredClone',
  'setTimeout',
  'clearTimeout',
  'setInterval',
  'clearInterval',
  'setImmediate',
  'clearImmediate',
].map((name) => [name, 'readonly']));

// A planted defect has to give a wrong answer, and a judge has to notice it. A copy that doesn't parse, or that uses a name
// which is gone, only stops, and the planted-defect runner says so hours later. So each planted copy of the second kernel is
// made here in memory and looked at. Before them, copies that are broken on purpose have to be found, or this proves nothing.
const BROKEN = ['const a = 1;\nmodule.exports = b;\n', 'const a = 1;\na = 2;\n', 'const a = ;\n'];
function plantedCopy(source, { name, find, replace }) {
  const first = typeof find === 'string' && find.length ? source.indexOf(find) : -1;
  if (first < 0 || first !== source.lastIndexOf(find)) {
    throw new Error(`Cannot plant "${name}": the text to replace must occur exactly once`);
  }
  return source.replace(find, () => replace);
}

const names = [];
const planted = {
  meta: { name: 'planted-copies', version: '1.0.0' },
  preprocess(text, filename) {
    const { defects, unit_defects: unitDefects } = JSON.parse(text);
    const all = [...defects, ...unitDefects];
    names.splice(0, names.length, ...all.map(({ name }) => ({ name, line: text.slice(0, text.indexOf(JSON.stringify(name))).split('\n').length })));
    const read = (file) => fs.readFileSync(path.join(path.dirname(filename), file), 'utf8');
    return [...BROKEN.map((copy) => ({ text: copy, filename: 'broken.js' })),
      ...all.map((defect) => ({ text: plantedCopy(read(defect.file), defect), filename: path.basename(defect.file) }))];
  },
  postprocess(messages) {
    const unseen = messages.slice(0, BROKEN.length).filter((said) => said.length !== 1).map(() => (
      { ruleId: null, severity: 2, line: 1, column: 1, message: 'a copy that is broken on purpose was not found' }));
    return [...unseen, ...messages.slice(BROKEN.length).flatMap((said, index) => said.map(({ ruleId, severity, message }) => (
      { ruleId, severity, line: names[index].line, column: 1, message: `with "${names[index].name}" planted: ${message}` })))];
  },
};

export default [
  { files: ['kernel2/defects.json'], processor: planted },
  {
    files: ['kernel2/defects.json/*.{js,mjs,cjs}'],
    languageOptions: { ecmaVersion: 2024, sourceType: 'commonjs', globals: node },
    linterOptions: { reportUnusedDisableDirectives: 'off' },
    rules: { 'no-undef': 'error', 'no-const-assign': 'error' },
  },
  {
    files: ['kernel2/**/*.{js,mjs,cjs}'],
    ignores: ['kernel2/defects.json/**'],
    languageOptions: { ecmaVersion: 2024, sourceType: 'commonjs', globals: node },
    linterOptions: { reportUnusedDisableDirectives: 'error' },
    rules: {
      'constructor-super': 'error',
      'for-direction': 'error',
      'getter-return': 'error',
      'no-async-promise-executor': 'error',
      'no-case-declarations': 'error',
      'no-class-assign': 'error',
      'no-compare-neg-zero': 'error',
      'no-cond-assign': 'error',
      'no-const-assign': 'error',
      'no-constant-binary-expression': 'error',
      'no-constant-condition': 'error',
      'no-debugger': 'error',
      'no-delete-var': 'error',
      'no-dupe-args': 'error',
      'no-dupe-class-members': 'error',
      'no-dupe-else-if': 'error',
      'no-dupe-keys': 'error',
      'no-duplicate-case': 'error',
      'no-empty': 'error',
      'no-empty-character-class': 'error',
      'no-empty-pattern': 'error',
      'no-empty-static-block': 'error',
      'no-ex-assign': 'error',
      'no-extra-boolean-cast': 'error',
      'no-fallthrough': 'error',
      'no-func-assign': 'error',
      'no-global-assign': 'error',
      'no-import-assign': 'error',
      'no-invalid-regexp': 'error',
      'no-irregular-whitespace': 'error',
      'no-loss-of-precision': 'error',
      'no-misleading-character-class': 'error',
      'no-new-native-nonconstructor': 'error',
      'no-nonoctal-decimal-escape': 'error',
      'no-obj-calls': 'error',
      'no-octal': 'error',
      'no-prototype-builtins': 'error',
      'no-redeclare': 'error',
      'no-regex-spaces': 'error',
      'no-self-assign': 'error',
      'no-setter-return': 'error',
      'no-shadow-restricted-names': 'error',
      'no-sparse-arrays': 'error',
      'no-this-before-super': 'error',
      'no-unassigned-vars': 'error',
      'no-undef': 'error',
      'no-unexpected-multiline': 'error',
      'no-unreachable': 'error',
      'no-unsafe-finally': 'error',
      'no-unsafe-negation': 'error',
      'no-unsafe-optional-chaining': 'error',
      'no-unused-labels': 'error',
      'no-unused-private-class-members': 'error',
      'no-unused-vars': ['error', { caughtErrors: 'none' }],
      'no-useless-assignment': 'error',
      'no-useless-backreference': 'error',
      'no-useless-catch': 'error',
      'no-useless-escape': 'error',
      'no-with': 'error',
      'preserve-caught-error': 'error',
      'require-yield': 'error',
      'use-isnan': 'error',
      'valid-typeof': 'error',
    },
  },
  {
    // An .mjs file is an ES module.
    files: ['kernel2/**/*.mjs'],
    languageOptions: { sourceType: 'module' },
  },
];
