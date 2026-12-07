import type { Metadata } from "next";

import { NotificationsPage } from "@/features/notifications/notifications-page";

export const metadata: Metadata = { title: "Notifications" };

export default function NotificationsRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Notifications</h1>
      <div className="mt-1 space-y-2 text-sm text-muted-foreground">
        <p>
          Choose where summaries of new videos are sent. Only you see your
          destinations.
        </p>
        <p>
          Each notification, and each test message, leaves this server: the
          video&apos;s title and summary go to Telegram, Google Chat or Slack. A
          token or webhook URL is stored encrypted and is never shown again once
          saved.
        </p>
      </div>
      <div className="mt-6">
        <NotificationsPage />
      </div>
    </>
  );
}
