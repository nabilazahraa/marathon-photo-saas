// Offline browser fixture only; uses the project's locked TypeScript dependency.
const ts = require("typescript");
module.exports = function (source) {
  return ts.transpileModule(source, { fileName: this.resourcePath, compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2023 } }).outputText;
};
