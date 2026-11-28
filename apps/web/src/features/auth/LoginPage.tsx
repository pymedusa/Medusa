import { useState } from "react";
import { useForm } from "@tanstack/react-form";
import { z } from "zod";
import { clearSession, sessionToken, webRoot } from "../../lib/api";
import { Button } from "../../components/Button";
const schema = z.object({
  username: z.string().min(1, "Enter your username"),
  password: z.string().min(1, "Enter your password"),
  remember: z.boolean(),
});
export function LoginPage() {
  const [error, setError] = useState("");
  const form = useForm({
    defaultValues: { username: "", password: "", remember: true },
    validators: { onSubmit: schema },
    onSubmit: async ({ value }) => {
      setError("");
      try {
        const response = await fetch(`${webRoot}/login`, {
          method: "POST",
          credentials: "same-origin",
          body: new URLSearchParams({
            next: new URLSearchParams(window.location.search).get("next") ?? "",
            username: value.username,
            password: value.password,
            ...(value.remember ? { remember_me: "1" } : {}),
          }),
        });
        clearSession();
        await sessionToken();
        const target = new URL(response.url, window.location.origin);
        window.location.assign(
          target.origin === window.location.origin &&
            (!webRoot || target.pathname.startsWith(`${webRoot}/`))
            ? target.href
            : `${webRoot}/home/`,
        );
      } catch {
        setError("Unable to sign in. Check your username and password.");
      }
    },
  });
  return (
    <main className="login-page">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void form.handleSubmit();
        }}
      >
        <h1>Medusa</h1>
        {(["username", "password"] as const).map((name) => (
          <form.Field key={name} name={name}>
            {(field) => (
              <div className="ctrlHolder">
                <label className="sr-only" htmlFor={name}>
                  {name === "username" ? "Username" : "Password"}
                </label>
                <input
                  placeholder={name === "username" ? "Username" : "Password"}
                  id={name}
                  autoComplete={name === "username" ? "username" : "current-password"}
                  type={name === "password" ? "password" : "text"}
                  value={field.state.value}
                  onChange={(e) => field.handleChange(e.target.value)}
                  onBlur={field.handleBlur}
                  required
                />
              </div>
            )}
          </form.Field>
        ))}
        <form.Field name="remember">
          {(field) => (
            <label className="remember-me">
              <input
                type="checkbox"
                checked={field.state.value}
                onChange={(event) => field.handleChange(event.target.checked)}
              />{" "}
              Remember me
            </label>
          )}
        </form.Field>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <form.Subscribe selector={(state) => state.isSubmitting}>
          {(pending) => (
            <Button type="submit" disabled={pending}>
              {pending ? "Signing in…" : "Login"}
            </Button>
          )}
        </form.Subscribe>
      </form>
    </main>
  );
}
