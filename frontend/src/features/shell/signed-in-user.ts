import type { components } from "@/shared/api/schema";

/**
 * What the shell needs to know about the person signed in. The app passes in
 * the accounts feature's user, which has these fields and more.
 */
export interface SignedInUser {
  username: string;
  role: components["schemas"]["UserRole"];
  /** For an administrator, the accounts waiting for approval; null for anyone else. */
  waiting_accounts: number | null;
}
