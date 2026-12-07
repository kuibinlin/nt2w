import type { components } from "@/shared/api/schema";
import { getFromApi } from "@/shared/api/server";

export type Account = components["schemas"]["Account"];

/**
 * Every account, those waiting for approval first, or "not permitted" when the
 * person asking is not an administrator: the API decides, not this page.
 */
export async function fetchAccounts(): Promise<Account[] | "not permitted"> {
  const response = await getFromApi("/admin/accounts");
  if (response.status === 403) return "not permitted";
  if (!response.ok) {
    throw new Error(
      `The API answered ${response.status} to GET /admin/accounts`,
    );
  }
  const list = (await response.json()) as components["schemas"]["AccountList"];
  return list.accounts;
}
