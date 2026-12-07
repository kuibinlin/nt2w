/**
 * The API's rules for usernames and passwords (backend: accounts/service.py),
 * checked in forms only to answer sooner: the API checks them again.
 */

export const USERNAME_PATTERN = /^[a-z0-9][a-z0-9._-]{2,31}$/i;
export const USERNAME_RULE =
  "Use 3 to 32 letters, digits, dots, dashes or underscores, starting with a letter or digit.";

export const MIN_PASSWORD_LENGTH = 12;
export const MAX_PASSWORD_LENGTH = 1024;
export const PASSWORD_HINT = `At least ${MIN_PASSWORD_LENGTH} characters. A few unrelated words are easy to remember and hard to guess.`;
