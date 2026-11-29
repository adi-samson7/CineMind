/** Sign in, registration and password recovery. */
import { useMutation } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";
import { Button } from "@/components/common/Button";
import { Field, Input, Logo } from "@/components/common";
import { useAuth } from "@/hooks/useAuth";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";

function AuthLayout({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  useDocumentTitle(title);
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <div className="hidden flex-col justify-between border-r border-line bg-surface p-12 lg:flex">
        <Logo />
        <div className="max-w-md">
          <p className="font-display text-4xl font-semibold leading-tight">
            Find what you will love, not just what is popular.
          </p>
          <p className="mt-5 text-muted">
            CineMind learns why you like what you like, from your ratings, viewing and feedback, and
            tells you the reason behind every suggestion.
          </p>
        </div>
        <p className="text-xs text-faint">A personal, local-first discovery app.</p>
      </div>
      <main className="flex items-center justify-center p-6">
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <Logo />
          </div>
          <h1 className="text-3xl font-semibold">{title}</h1>
          <p className="mt-2 text-sm text-muted">{subtitle}</p>
          <div className="mt-8">{children}</div>
        </motion.div>
      </main>
    </div>
  );
}

function FormError({ error }: { error: Error | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-lg border border-bad/30 bg-bad/10 px-3 py-2 text-sm text-bad">
      {error.message}
    </p>
  );
}

const submit = (handler: () => void) => (event: FormEvent) => {
  event.preventDefault();
  handler();
};

function GuestButton() {
  const { continueAsGuest } = useAuth();
  const action = useMutation({ mutationFn: continueAsGuest });
  return (
    <div className="mt-6 space-y-2 border-t border-line pt-5">
      <FormError error={action.error} />
      <Button size="lg" className="w-full" loading={action.isPending} onClick={() => action.mutate()}>
        Continue as guest
      </Button>
      <p className="text-center text-xs text-faint">
        No e-mail needed. Guest data is removed after 30 days without use.
      </p>
    </div>
  );
}

export function Login() {
  const { user, login } = useAuth();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const action = useMutation({ mutationFn: () => login(email, password) });
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  if (user) return <Navigate to={user.onboarding_completed ? from : "/onboarding"} replace />;
  return (
    <AuthLayout title="Sign in" subtitle="Welcome back.">
      <form className="space-y-4" onSubmit={submit(() => action.mutate())}>
        <Field label="E-mail">
          {(id) => <Input id={id} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
        </Field>
        <Field label="Password">
          {(id) => <Input id={id} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}
        </Field>
        <FormError error={action.error} />
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={action.isPending}>
          Sign in
        </Button>
      </form>
      <div className="mt-5 flex justify-between text-sm">
        <Link to="/forgot-password" className="text-muted hover:text-ink">
          Forgot password?
        </Link>
        <Link to="/register" className="text-accent hover:underline">
          Create an account
        </Link>
      </div>
      <GuestButton />
    </AuthLayout>
  );
}

export function Register() {
  const { user, register } = useAuth();
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const action = useMutation({ mutationFn: () => register(form.email, form.password, form.name) });
  if (user) return <Navigate to={user.onboarding_completed ? "/" : "/onboarding"} replace />;
  const bind = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value })),
  });
  return (
    <AuthLayout title="Create your account" subtitle="Your data stays on this installation.">
      <form className="space-y-4" onSubmit={submit(() => action.mutate())}>
        <Field label="Display name">
          {(id) => <Input id={id} autoComplete="name" required maxLength={80} {...bind("name")} />}
        </Field>
        <Field label="E-mail">{(id) => <Input id={id} type="email" autoComplete="email" required {...bind("email")} />}</Field>
        <Field label="Password" hint="At least 8 characters, mixing letters with a number or symbol.">
          {(id) => <Input id={id} type="password" autoComplete="new-password" required minLength={8} {...bind("password")} />}
        </Field>
        <FormError error={action.error} />
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={action.isPending}>
          Create account
        </Button>
      </form>
      <p className="mt-5 text-sm text-muted">
        Already registered?{" "}
        <Link to="/login" className="text-accent hover:underline">
          Sign in
        </Link>
      </p>
      <GuestButton />
    </AuthLayout>
  );
}

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const action = useMutation({
    mutationFn: () => api.post<{ message: string; delivery: string }>("/auth/password/forgot", { email }),
  });
  return (
    <AuthLayout title="Reset your password" subtitle="We will send a link that works for 45 minutes.">
      {action.data ? (
        <div role="status" className="space-y-3 text-sm">
          <p>{action.data.message}</p>
          {action.data.delivery === "local_outbox" && (
            <p className="rounded-lg border border-accent/30 bg-accent/10 p-3 text-muted">
              E-mail is not configured on this installation. The link was written to the{" "}
              <code className="text-ink">outbox</code> folder inside the CineMind data directory.
            </p>
          )}
        </div>
      ) : (
        <form className="space-y-4" onSubmit={submit(() => action.mutate())}>
          <Field label="E-mail">
            {(id) => <Input id={id} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <FormError error={action.error} />
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={action.isPending}>
            Send reset link
          </Button>
        </form>
      )}
      <Link to="/login" className="mt-5 inline-block text-sm text-accent hover:underline">
        Back to sign in
      </Link>
    </AuthLayout>
  );
}

export function ResetPassword() {
  // The token travels in the URL fragment so it never reaches server logs.
  const token = new URLSearchParams(useLocation().hash.slice(1)).get("token") ?? "";
  const [password, setPassword] = useState("");
  const navigate = useNavigate();
  const action = useMutation({
    mutationFn: () => api.post("/auth/password/reset", { token, password }),
    onSuccess: () => navigate("/login", { replace: true }),
  });
  return (
    <AuthLayout title="Choose a new password" subtitle="Other sessions will be signed out.">
      {token ? (
        <form className="space-y-4" onSubmit={submit(() => action.mutate())}>
          <Field label="New password">
            {(id) => <Input id={id} type="password" autoComplete="new-password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          <FormError error={action.error} />
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={action.isPending}>
            Update password
          </Button>
        </form>
      ) : (
        <p role="alert" className="text-sm text-bad">
          This link is incomplete.{" "}
          <Link to="/forgot-password" className="underline">
            Request a new one.
          </Link>
        </p>
      )}
    </AuthLayout>
  );
}
