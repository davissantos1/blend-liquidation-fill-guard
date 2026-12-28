/* Transpile ESM-only node_modules files to CommonJS so Jest can require() them. */
const ts = require('typescript');
const crypto = require('crypto');

module.exports = {
  getCacheKey(src, filename) {
    return crypto.createHash('sha256').update(src).update(filename).update('keeper-esm-cjs-1').digest('hex');
  },
  process(src, filename) {
    const out = ts.transpileModule(src, {
      fileName: filename,
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, allowJs: true, esModuleInterop: true },
    });
    return { code: out.outputText };
  },
};
