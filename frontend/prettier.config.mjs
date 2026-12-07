import { fileURLToPath } from "node:url";

/**
 * Formatting for the frontend. The Tailwind plugin sorts class names and must be
 * last. It is resolved from this file, not by name, because Prettier looks a
 * name up from the directory it runs in, and the pre-commit and format-on-edit
 * hooks run it from the repository root.
 */
const prettierConfig = {
  plugins: [fileURLToPath(import.meta.resolve("prettier-plugin-tailwindcss"))],
};

export default prettierConfig;
