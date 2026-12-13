"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm, useWatch, type UseFormRegisterReturn } from "react-hook-form";
import { cn } from "cn";
import { z } from "zod";

import {
  addDestination,
  destinationsKey,
  failureMessage,
  type Destination,
  type Platform,
} from "@/features/notifications/destinations-api";
import {
  platformForms,
  platforms,
  type PlatformField,
} from "@/features/notifications/platforms";
import { ApiError } from "@/shared/api/request";
import { fieldError } from "@/shared/api/problem";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { fieldDescription, FormField } from "@/shared/ui/form-field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";

const NAME_HINT =
  "Your own name for it, such as Family chat. Leave it empty to use the platform's name.";

const destinationSchema = z
  .object({
    platform: z.enum(["telegram", "google_chat", "slack"]),
    name: z.string().trim().max(80, "Use at most 80 characters."),
    bot_token: z.string().trim(),
    chat_id: z.string().trim(),
    webhook_url: z.string().trim(),
  })
  .superRefine((values, context) => {
    for (const field of platformForms[values.platform].fields) {
      if (values[field.name] === "") {
        context.addIssue({
          code: "custom",
          path: [field.name],
          message: `Enter the ${field.label.toLowerCase()}.`,
        });
      }
    }
  });

type NewDestination = z.infer<typeof destinationSchema>;

interface Addition {
  platform: Platform;
  name: string;
  fields: Record<string, string>;
}

/**
 * Add a destination: choose the platform, paste what it gives you, save
 * (design brief, T6). The API checks every value; a refusal is shown under
 * its field and keeps what was typed. Once saved, the secret leaves the form
 * and is never shown again.
 */
export function AddDestinationForm({
  onAdded,
}: {
  onAdded: (destination: Destination) => void;
}) {
  const queryClient = useQueryClient();
  const add = useMutation({
    mutationFn: ({ platform, name, fields }: Addition) =>
      addDestination(platform, name, fields),
  });
  const [failure, setFailure] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    setError,
    control,
    formState: { errors, isSubmitting },
  } = useForm<NewDestination>({
    resolver: zodResolver(destinationSchema),
    defaultValues: {
      platform: "telegram",
      name: "",
      bot_token: "",
      chat_id: "",
      webhook_url: "",
    },
  });
  const platform = useWatch({ control, name: "platform" });
  const form = platformForms[platform];

  async function submit(values: NewDestination) {
    setFailure(null);
    const fields = Object.fromEntries(
      form.fields.map((field) => [field.name, values[field.name]]),
    );
    try {
      const destination = await add.mutateAsync({
        platform: values.platform,
        name: values.name || form.label,
        fields,
      });
      reset({
        ...values,
        name: "",
        bot_token: "",
        chat_id: "",
        webhook_url: "",
      });
      onAdded(destination);
      await queryClient.invalidateQueries({ queryKey: destinationsKey });
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        let shownByField = false;
        for (const name of [
          "name",
          ...form.fields.map((field) => field.name),
        ] as const) {
          const path = name === "name" ? "name" : `fields.${name}`;
          const message = fieldError(error.problem, path);
          if (message) {
            setError(name, { message }, { shouldFocus: !shownByField });
            shownByField = true;
          }
        }
        if (shownByField) return;
      }
      setFailure(failureMessage(error, "Adding this destination"));
    }
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(submit)(event)}
      className="space-y-5"
    >
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Platform</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {platforms.map((value) => (
            <label
              key={value}
              className={cn(
                "flex min-h-11 cursor-pointer items-center gap-3 rounded-md border px-3 text-sm font-medium",
                "has-[:checked]:border-primary has-[:checked]:bg-accent has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/50",
              )}
            >
              <input
                type="radio"
                value={value}
                className="size-4 accent-primary"
                {...register("platform")}
              />
              {platformForms[value].label}
            </label>
          ))}
        </div>
      </fieldset>

      <FormField
        id="destination-name"
        label="Name (optional)"
        hint={NAME_HINT}
        error={errors.name?.message}
      >
        <Input
          id="destination-name"
          autoComplete="off"
          enterKeyHint="next"
          className="h-11 md:text-base"
          aria-invalid={errors.name ? true : undefined}
          aria-describedby={fieldDescription("destination-name", {
            hint: NAME_HINT,
            error: errors.name?.message,
          })}
          {...register("name")}
        />
      </FormField>

      {form.fields.map((field, index) => (
        <SecretField
          key={`${platform}-${field.name}`}
          field={field}
          isLast={index === form.fields.length - 1}
          error={errors[field.name]?.message}
          registration={register(field.name)}
        />
      ))}

      <Button
        type="submit"
        size="lg"
        className="h-11 w-full sm:w-auto"
        disabled={isSubmitting}
      >
        {isSubmitting && <Spinner aria-hidden="true" />}
        {isSubmitting ? "Adding…" : "Add destination"}
      </Button>
      {failure && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}
    </form>
  );
}

/**
 * A token, chat ID or webhook URL: pasted, not remembered or corrected by the
 * browser. The last field's keyboard key says "go": pressing it submits the form.
 */
function SecretField({
  field,
  isLast,
  error,
  registration,
}: {
  field: PlatformField;
  isLast: boolean;
  error: string | undefined;
  registration: UseFormRegisterReturn;
}) {
  const id = `destination-${field.name}`;
  return (
    <FormField id={id} label={field.label} hint={field.hint} error={error}>
      <Input
        id={id}
        type={field.inputMode === "url" ? "url" : "text"}
        inputMode={field.inputMode}
        autoComplete="off"
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        enterKeyHint={isLast ? "go" : "next"}
        className="h-11 font-mono md:text-base"
        aria-invalid={error ? true : undefined}
        aria-describedby={fieldDescription(id, { hint: field.hint, error })}
        {...registration}
      />
    </FormField>
  );
}
