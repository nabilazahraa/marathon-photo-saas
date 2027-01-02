// Cross-platform test environment; never imported by the application.
process.env.NODE_ENV = "test";

// Render real TSX view components in Node's test runner; application builds use Next.
import { registerHooks } from "node:module";
import { readFileSync } from "node:fs";
import ts from "typescript";
registerHooks({
  // Next finds this module by its short name, and Node 22 cannot load the real one here, so a
  // stand-in renders the same link, as in the other page tests.
  resolve(specifier, context, nextResolve) {
    return nextResolve(specifier === "next/link" ? "next/link.js" : specifier, context);
  },
  load(url, context, nextLoad) {
    if (url.endsWith("/node_modules/next/link.js")) {
      return {
        shortCircuit: true,
        format: "module",
        source: `import { createElement } from "react";
          export default function Link({ prefetch, ...props }) { return createElement("a", props); }`,
      };
    }
    if (!url.endsWith(".tsx")) return nextLoad(url, context);
    return {
      shortCircuit: true,
      format: "module",
      source: ts.transpileModule(readFileSync(new URL(url), "utf8"), {
        compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ESNext },
      }).outputText,
    };
  },
});
