import type { Metadata } from "next";

import { SettingsPage } from "@/features/settings/settings-page";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        How N2Watch shows times and opens videos for you. Only you see your
        settings.
      </p>
      <div className="mt-6">
        <SettingsPage />
      </div>
    </>
  );
}
