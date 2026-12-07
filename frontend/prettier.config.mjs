import { fileURLToPath } from "node:url";

/**
 * Formatting for the frontend. The Tailwind plugin sorts class names and must be
 * last. It is resolved from this file, not by name, because Prettier looks a
 * name up from the directory it runs in, and the pre-commit and format-on-edit
 * hooks run it from the repository root.
 */
const prettierConfig = {
  plugins: [fileURLToPath(import.meta.resolve("prettier-plugin-tailwindcss"))],
  // Where the design tokens are, so that classes such as bg-background sort
  // like Tailwind's own. An absolute path, for the same reason as above.
  tailwindStylesheet: fileURLToPath(
    new URL("./src/app/globals.css", import.meta.url),
  ),
};

export default prettierConfig;
