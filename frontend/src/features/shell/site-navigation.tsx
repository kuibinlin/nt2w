"use client";

import {
  BellIcon,
  CalendarClockIcon,
  CircleUserIcon,
  NewspaperIcon,
  SearchIcon,
  SettingsIcon,
  ShieldCheckIcon,
  TvIcon,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "cn";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/shared/ui/dropdown-menu";

/**
 * The main navigation (design brief, "Where it is used"): Feed, Search and
 * Channels, then an Account menu. One list, styled by width: a bar at the
 * bottom of a phone, a sidebar on a desktop, with the same items in the same
 * order under the same names.
 */

interface Destination {
  href: string;
  label: string;
  icon: LucideIcon;
}

const primaryDestinations: Destination[] = [
  { href: "/", label: "Feed", icon: NewspaperIcon },
  { href: "/search", label: "Search", icon: SearchIcon },
  { href: "/channels", label: "Channels", icon: TvIcon },
];

const accountDestinations: Destination[] = [
  { href: "/schedule", label: "Schedule", icon: CalendarClockIcon },
  { href: "/notifications", label: "Notifications", icon: BellIcon },
  { href: "/settings", label: "Settings", icon: SettingsIcon },
  // Shown to everyone until roles exist (roadmap M1, slice 6).
  { href: "/admin", label: "Admin", icon: ShieldCheckIcon },
];

// 56 px tall on a phone (a touch target of at least 44 px); a row on a desktop.
const itemClassName =
  "flex h-14 w-full flex-col items-center justify-center gap-1 rounded-md text-xs font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground md:h-10 md:flex-row md:justify-start md:gap-3 md:px-3 md:text-sm [&_svg]:size-5 md:[&_svg]:size-4";
const currentItemClassName = "bg-accent font-semibold text-foreground";

function isCurrent(href: string, pathname: string) {
  return href === "/"
    ? pathname === "/"
    : pathname === href || pathname.startsWith(`${href}/`);
}

export function SiteNavigation() {
  const pathname = usePathname();

  return (
    <nav
      aria-label="Main"
      className="bg-background fixed inset-x-0 bottom-0 z-40 border-t pb-[env(safe-area-inset-bottom)] md:sticky md:top-0 md:bottom-auto md:flex md:h-dvh md:w-56 md:shrink-0 md:flex-col md:border-t-0 md:border-r md:p-3"
    >
      <p className="hidden px-3 pt-3 pb-6 text-base font-semibold tracking-tight md:block">
        N2Watch
      </p>
      <ul className="grid grid-cols-4 gap-1 px-1 py-1 md:flex md:flex-1 md:flex-col md:p-0">
        {primaryDestinations.map(({ href, label, icon: Icon }) => {
          const current = isCurrent(href, pathname);
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={current ? "page" : undefined}
                className={cn(itemClassName, current && currentItemClassName)}
              >
                <Icon aria-hidden="true" />
                {label}
              </Link>
            </li>
          );
        })}
        {/* Last, and at the foot of the sidebar, so the menu opens upwards in both layouts. */}
        <li className="md:mt-auto">
          <AccountMenu pathname={pathname} />
        </li>
      </ul>
    </nav>
  );
}

function AccountMenu({ pathname }: { pathname: string }) {
  const onAccountPage = accountDestinations.some(({ href }) =>
    isCurrent(href, pathname),
  );

  // Not modal: a modal menu hides the rest of the page from screen readers
  // (aria-hidden) while it stays focusable, which axe rightly reports.
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger
        className={cn(itemClassName, onAccountPage && currentItemClassName)}
      >
        <CircleUserIcon aria-hidden="true" />
        Account
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="end" className="min-w-48">
        {accountDestinations.map(({ href, label, icon: Icon }) => {
          const current = isCurrent(href, pathname);
          return (
            <DropdownMenuItem
              key={href}
              asChild
              className={cn("min-h-11 md:min-h-9", current && "font-semibold")}
            >
              <Link href={href} aria-current={current ? "page" : undefined}>
                <Icon aria-hidden="true" />
                {label}
              </Link>
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
