"use client";

import {
  BellIcon,
  CalendarClockIcon,
  CircleUserIcon,
  KeyRoundIcon,
  LogOutIcon,
  NewspaperIcon,
  SearchIcon,
  SettingsIcon,
  ShieldCheckIcon,
  TvIcon,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { cn } from "cn";

import type { SignedInUser } from "@/features/shell/signed-in-user";
import { Badge } from "@/shared/ui/badge";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/shared/ui/dropdown-menu";

interface Destination {
  href: string;
  label: string;
  icon: LucideIcon;
  adminOnly?: boolean;
}

const primaryDestinations: Destination[] = [
  // Search comes first, though the Feed stays the home page (design brief).
  { href: "/search", label: "Search", icon: SearchIcon },
  { href: "/", label: "Feed", icon: NewspaperIcon },
  { href: "/channels", label: "Channels", icon: TvIcon },
];

const accountDestinations: Destination[] = [
  { href: "/schedule", label: "Schedule", icon: CalendarClockIcon },
  { href: "/notifications", label: "Notifications", icon: BellIcon },
  { href: "/settings", label: "Settings", icon: SettingsIcon },
  { href: "/change-password", label: "Change password", icon: KeyRoundIcon },
  // Hidden from other users as a courtesy; the API refuses them anyway.
  { href: "/admin", label: "Admin", icon: ShieldCheckIcon, adminOnly: true },
];

// On a phone each item fills its cell of the bar (55 px, a touch target of at
// least 44 px); on a desktop it is a row.
const itemClassName =
  "flex h-full w-full flex-col items-center justify-center gap-1 rounded-md text-xs font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground md:h-10 md:flex-row md:justify-start md:gap-3 md:px-3 md:text-sm [&_svg]:size-5 md:[&_svg]:size-4";
const currentItemClassName = "bg-accent font-semibold text-foreground";

function isCurrent(href: string, pathname: string) {
  // The Feed's section holds the Videos list and every video's page.
  if (href === "/") return pathname === "/" || isUnder("/videos", pathname);
  return isUnder(href, pathname);
}

function isUnder(href: string, pathname: string) {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * The main navigation (design brief, "Where it is used"): Feed, Search and
 * Channels, then an Account menu. One list, styled by width: a bar at the
 * bottom of a phone, a sidebar on a desktop, with the same items in the same
 * order under the same names. The bar is exactly --navigation-bar-height tall
 * above the safe area, which the page's padding and scroll padding allow for.
 */
export function SiteNavigation({ user }: { user: SignedInUser }) {
  const pathname = usePathname();

  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-40 bg-background pb-[env(safe-area-inset-bottom)] md:sticky md:top-0 md:bottom-auto md:flex md:h-dvh md:w-56 md:shrink-0 md:flex-col md:border-r md:p-3"
    >
      <p className="hidden px-3 pt-3 pb-6 text-base font-semibold tracking-tight md:block">
        NT2W
      </p>
      <ul className="grid h-(--navigation-bar-height) grid-cols-4 gap-1 border-t p-1 md:flex md:h-auto md:flex-1 md:flex-col md:border-t-0 md:p-0">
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
          <AccountMenu pathname={pathname} user={user} />
        </li>
      </ul>
    </nav>
  );
}

function AccountMenu({
  pathname,
  user,
}: {
  pathname: string;
  user: SignedInUser;
}) {
  const router = useRouter();
  const [signOutFailed, setSignOutFailed] = useState(false);
  const destinations = accountDestinations.filter(
    ({ adminOnly }) => !adminOnly || user.role === "admin",
  );
  const onAccountPage = destinations.some(({ href }) =>
    isCurrent(href, pathname),
  );
  // Accounts waiting for approval must be impossible to miss (design brief, T8).
  const waiting = user.waiting_accounts ?? 0;

  // On a shared computer, believing you signed out when you did not is the
  // failure that matters: say so, and stay where you are.
  async function signOut() {
    setSignOutFailed(false);
    const response = await fetch("/api/auth/logout", { method: "POST" }).catch(
      () => null,
    );
    if (!response?.ok) {
      setSignOutFailed(true);
      return;
    }
    router.replace("/login");
    router.refresh();
  }

  // Not modal: a modal menu hides the rest of the page from screen readers
  // (aria-hidden) while it stays focusable, which axe rightly reports.
  // On an account page the trigger is marked current, since the items that say
  // so are hidden while the menu is closed; "true", not "page", because the
  // trigger stands for the section.
  return (
    <>
      {signOutFailed && (
        <p
          role="alert"
          className="fixed inset-x-0 top-0 z-50 border-b border-destructive bg-background px-4 py-3 text-sm font-medium text-destructive"
        >
          You are still signed in: signing out did not work. Check your
          connection and try again.
        </p>
      )}
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger
          aria-current={onAccountPage ? "true" : undefined}
          className={cn(
            itemClassName,
            "data-[state=open]:bg-accent data-[state=open]:text-foreground",
            onAccountPage && currentItemClassName,
          )}
        >
          <span className="relative">
            <CircleUserIcon aria-hidden="true" />
            {/* On a phone, on the icon; on a desktop, beside the word, where it is larger. */}
            {waiting > 0 && (
              <span
                aria-hidden="true"
                className="absolute -top-1.5 -right-2.5 min-w-4 rounded-full bg-primary px-1 text-center text-[0.625rem] leading-4 font-semibold text-primary-foreground md:hidden"
              >
                {waiting}
              </span>
            )}
          </span>
          Account
          {waiting > 0 && (
            <>
              <Badge
                aria-hidden="true"
                className="ml-auto hidden md:inline-flex"
              >
                {waiting} waiting
              </Badge>
              <span className="sr-only">
                {`, ${waiting} ${waiting === 1 ? "account" : "accounts"} waiting for approval`}
              </span>
            </>
          )}
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="end" className="min-w-48">
          <DropdownMenuLabel className="font-normal text-muted-foreground">
            Signed in as{" "}
            <span className="font-medium text-foreground">{user.username}</span>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          {destinations.map(({ href, label, icon: Icon }) => {
            const current = isCurrent(href, pathname);
            return (
              <DropdownMenuItem
                key={href}
                asChild
                className={cn(
                  "min-h-11 md:min-h-9",
                  current && "font-semibold",
                )}
              >
                <Link href={href} aria-current={current ? "page" : undefined}>
                  <Icon aria-hidden="true" />
                  {label}
                  {href === "/admin" && waiting > 0 && (
                    <Badge className="ml-auto">{waiting} waiting</Badge>
                  )}
                </Link>
              </DropdownMenuItem>
            );
          })}
          <DropdownMenuSeparator />
          <DropdownMenuItem
            className="min-h-11 md:min-h-9"
            onSelect={() => void signOut()}
          >
            <LogOutIcon aria-hidden="true" />
            Sign out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  );
}
