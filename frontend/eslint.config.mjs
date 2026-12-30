import { defineConfig, globalIgnores } from "eslint/config";
import nextTypescript from "eslint-config-next/typescript";
import nextVitals from "eslint-config-next/core-web-vitals";

export default defineConfig([
  ...nextVitals,
  ...nextTypescript,
  globalIgnores([".next/**", "public/landing.js", "next-env.d.ts", "src/lib/schema.d.ts", "playwright-report/**", "test-results/**"]),
]);
