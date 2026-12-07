"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { administer } from "@/features/admin/administer";
import { TemporaryPassword } from "@/features/admin/temporary-password";
import { fieldError } from "@/shared/api/problem";
import type { components } from "@/shared/api/schema";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { fieldDescription, FormField } from "@/shared/ui/form-field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";

// The API's rule (backend: accounts/service.py), checked here only to answer sooner.
const USERNAME_PATTERN = /^[a-z0-9][a-z0-9._-]{2,31}$/i;
const USERNAME_HINT =
  "3 to 32 letters, digits, dots, dashes or underscores. They sign in with it.";

const newAccountSchema = z.object({
  username: z
    .string()
    .trim()
    .regex(
      USERNAME_PATTERN,
      "Use 3 to 32 letters, digits, dots, dashes or underscores, starting with a letter or digit.",
    ),
  email: z
    .string()
    .trim()
    .email("Enter an email address, like name@example.org."),
  administrator: z.boolean(),
});

type NewAccount = z.infer<typeof newAccountSchema>;

interface Created {
  username: string;
  temporaryPassword: string;
}

/**
 * Create an account that can sign in at once. Its temporary password is shown
 * here, once, to be passed on.
 */
export function CreateAccountForm() {
  const router = useRouter();
  const [failure, setFailure] = useState<string | null>(null);
  const [created, setCreated] = useState<Created | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<NewAccount>({
    resolver: zodResolver(newAccountSchema),
    defaultValues: { username: "", email: "", administrator: false },
  });

  async function createAccount({ username, email, administrator }: NewAccount) {
    setFailure(null);
    setCreated(null);
    const outcome = await administer<components["schemas"]["CreatedAccount"]>(
      "POST",
      "/admin/accounts",
      { username, email, role: administrator ? "admin" : "user" },
    );
    if (!outcome.ok) {
      const usernameError = fieldError(outcome.problem, "username");
      const emailError = fieldError(outcome.problem, "email");
      if (usernameError) setError("username", { message: usernameError });
      if (emailError) setError("email", { message: emailError });
      if (!usernameError && !emailError) setFailure(outcome.message);
      return;
    }
    reset();
    setCreated({
      username: outcome.value.account.username,
      temporaryPassword: outcome.value.temporary_password,
    });
    router.refresh();
  }

  return (
    <div className="mt-3 space-y-5">
      {created && (
        <TemporaryPassword
          username={created.username}
          password={created.temporaryPassword}
          onDone={() => setCreated(null)}
        />
      )}
      <form
        noValidate
        onSubmit={(event) => void handleSubmit(createAccount)(event)}
        className="space-y-5"
      >
        <FormField
          id="new-username"
          label="Username"
          hint={USERNAME_HINT}
          error={errors.username?.message}
        >
          <Input
            id="new-username"
            autoComplete="off"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="next"
            className="h-11"
            aria-invalid={errors.username ? true : undefined}
            aria-describedby={fieldDescription("new-username", {
              hint: USERNAME_HINT,
              error: errors.username?.message,
            })}
            {...register("username")}
          />
        </FormField>
        <FormField id="new-email" label="Email" error={errors.email?.message}>
          <Input
            id="new-email"
            type="email"
            inputMode="email"
            autoComplete="off"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="done"
            className="h-11"
            aria-invalid={errors.email ? true : undefined}
            aria-describedby={fieldDescription("new-email", {
              error: errors.email?.message,
            })}
            {...register("email")}
          />
        </FormField>
        <label className="flex min-h-11 items-center gap-3 text-sm">
          <input
            type="checkbox"
            className="size-5 accent-primary"
            {...register("administrator")}
          />
          Make this account an administrator
        </label>
        <Button
          type="submit"
          size="lg"
          className="h-11 w-full sm:w-auto"
          disabled={isSubmitting}
        >
          {isSubmitting && <Spinner aria-hidden="true" />}
          {isSubmitting ? "Creating…" : "Create account"}
        </Button>
        {failure && (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{failure}</AlertDescription>
          </Alert>
        )}
      </form>
    </div>
  );
}
