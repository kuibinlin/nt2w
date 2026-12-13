import Link from "next/link";
import { cn } from "cn";

const views = [
  { href: "/", label: "Last 7 days" },
  { href: "/videos", label: "All videos" },
] as const;

/**
 * The two views of the videos of followed channels, the Feed's last seven days
 * and all of them, as links under the page's heading; the current one is
 * marked (UX-108).
 */
export function LibraryViews({
  current,
}: {
  current: (typeof views)[number]["href"];
}) {
  return (
    <nav aria-label="Which videos" className="mt-3">
      <ul className="flex flex-wrap gap-2">
        {views.map(({ href, label }) => (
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
