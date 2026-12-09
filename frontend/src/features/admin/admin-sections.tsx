import Link from "next/link";
import { cn } from "cn";

const sections = [
  { href: "/admin", label: "Accounts" },
  { href: "/admin/jobs", label: "Jobs" },
] as const;

/** The two Admin pages, as links under the page's heading; the current one is marked. */
export function AdminSections({
  current,
}: {
  current: (typeof sections)[number]["href"];
}) {
  return (
    <nav aria-label="Admin" className="mt-3">
      <ul className="flex gap-2">
        {sections.map(({ href, label }) => (
          <li key={href}>
            <Link
              href={href}
              aria-current={href === current ? "page" : undefined}
              className={cn(
                "inline-flex h-11 items-center rounded-md border px-4 text-sm font-medium hover:bg-accent hover:text-accent-foreground",
                href === current &&
                  "border-foreground bg-accent text-foreground",
              )}
            >
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
