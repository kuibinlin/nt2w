/**
 * What the shell needs to know about the person signed in. The app passes in
 * the accounts feature's user, which has these fields and more.
 */
export interface SignedInUser {
  username: string;
  role: "admin" | "user";
}
