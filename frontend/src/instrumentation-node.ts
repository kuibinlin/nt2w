import { ConfigError, readServerConfig } from "@/shared/lib/config";

/**
 * Stop the server if its configuration is missing or invalid.
 *
 * Next.js only logs an error thrown during start-up and goes on serving, which
 * would turn a missing setting into a 500 on every request.
 */
export function stopUnlessConfigured() {
  try {
    readServerConfig(process.env);
  } catch (error) {
    if (!(error instanceof ConfigError)) throw error;
    console.error(error.message);
    process.exit(1);
  }
}
