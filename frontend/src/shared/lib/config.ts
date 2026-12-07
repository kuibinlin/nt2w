/**
 * The web server's settings, read from its environment and checked.
 *
 * Every setting is an environment variable named N2WATCH_<NAME>, listed with a
 * placeholder in .env.example. Nothing else in the web application reads
 * process.env.
 */

export interface ServerConfig {
  /** Where the web server reaches the API on the private network, e.g. http://api:8000. */
  apiInternalUrl: URL;
}

export class ConfigError extends Error {
  override name = "ConfigError";
}

const API_INTERNAL_URL = "N2WATCH_API_INTERNAL_URL";

export function readServerConfig(
  environment: Record<string, string | undefined>,
): ServerConfig {
  const value = environment[API_INTERNAL_URL];
  if (!value) {
    throw new ConfigError(
      `Invalid configuration. ${API_INTERNAL_URL}: missing (for example http://api:8000)`,
    );
  }

  const url = URL.parse(value);
  if (url === null || (url.protocol !== "http:" && url.protocol !== "https:")) {
    throw new ConfigError(
      `Invalid configuration. ${API_INTERNAL_URL}: must be an http:// or https:// address`,
    );
  }

  return { apiInternalUrl: url };
}
