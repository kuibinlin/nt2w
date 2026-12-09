import { existsSync, readdirSync } from "node:fs";

import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypeScript from "eslint-config-next/typescript";
import jsxA11y from "eslint-plugin-jsx-a11y";
import typescriptEslint from "typescript-eslint";

// One direction of imports: shared → features → app (ADR-0003). A feature
// imports no other feature; what two features need moves to shared.
const features = existsSync("src/features")
  ? readdirSync("src/features", { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .map((entry) => entry.name)
  : [];

const importBoundaries = [
  {
    target: "./src/shared",
    from: ["./src/features", "./src/app"],
    message: "shared imports neither features nor app.",
  },
  {
    target: "./src/features",
    from: "./src/app",
    message: "A feature does not import from app.",
  },
  ...features.map((feature) => ({
    target: `./src/features/${feature}`,
    from: "./src/features",
    except: [`./${feature}`],
    message:
      "A feature does not import another feature; move what both need to shared.",
  })),
];

export default defineConfig([
  ...nextVitals,
  ...nextTypeScript,
  // eslint-config-next registers the jsx-a11y plugin but turns on only a few of
  // its rules; this turns on the plugin's recommended set (WCAG floor, OD-31).
  { rules: jsxA11y.flatConfigs.recommended.rules },
  typescriptEslint.configs.recommendedTypeChecked,
  typescriptEslint.configs.stylisticTypeChecked,
  {
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      "import/no-restricted-paths": ["error", { zones: importBoundaries }],
    },
  },
  {
    files: ["**/*.mjs"],
    extends: [typescriptEslint.configs.disableTypeChecked],
  },
  // Generated files: next-env.d.ts by Next.js, schema.ts by `make api-types`.
  globalIgnores([
    ".next/**",
    "node_modules/**",
    "next-env.d.ts",
    "src/shared/api/schema.ts",
  ]),
]);
