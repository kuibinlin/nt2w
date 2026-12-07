import type { Platform } from "@/features/notifications/destinations-api";

export interface PlatformField {
  /** The field's name in the API's `fields`. */
  name: "bot_token" | "chat_id" | "webhook_url";
  label: string;
  hint: string;
  inputMode: "text" | "url";
}

export interface PlatformForm {
  label: string;
  fields: PlatformField[];
}

/**
 * What each platform asks for, in the order the person finds it. The API
 * checks every value; these only say what to paste and where to find it.
 */
export const platformForms: Record<Platform, PlatformForm> = {
  telegram: {
    label: "Telegram",
    fields: [
      {
        name: "bot_token",
        label: "Bot token",
        hint: "From @BotFather in Telegram, such as 123456789:AA…",
        inputMode: "text",
      },
      {
        name: "chat_id",
        label: "Chat ID",
        hint: "The chat's number, such as -1001234567890, or a public channel's @name. Add the bot to the chat first.",
        inputMode: "text",
      },
    ],
  },
  google_chat: {
    label: "Google Chat",
    fields: [
      {
        name: "webhook_url",
        label: "Webhook URL",
        hint: "In the space: Apps & integrations, then Webhooks. It starts with https://chat.googleapis.com/",
        inputMode: "url",
      },
    ],
  },
  slack: {
    label: "Slack",
    fields: [
      {
        name: "webhook_url",
        label: "Webhook URL",
        hint: "From an incoming webhook of a Slack app. It starts with https://hooks.slack.com/services/",
        inputMode: "url",
      },
    ],
  },
};

export const platforms = Object.keys(platformForms) as Platform[];
