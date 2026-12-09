import { notFound } from "next/navigation";

// Any address no page matches is answered inside the signed-in shell, so that
// the not-found page has the navigation and asks for a session like the rest.
export default function MissingPage() {
  notFound();
}
