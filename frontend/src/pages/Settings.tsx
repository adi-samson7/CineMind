import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Trash2, Upload } from "lucide-react";
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { Button } from "@/components/common/Button";
import { Dialog } from "@/components/common/Dialog";
import { Card, Chip, ErrorState, Field, Input, PageHeader, Select, Skeleton, Tabs, Textarea } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import {
  GenrePicker,
  MultiPicker,
  StyleQuestions,
  usePreferenceOptions,
  type Draft,
} from "@/components/recommendations/PreferenceFields";
import { useAuth } from "@/hooks/useAuth";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { PreferenceOptions, Preferences, User } from "@/types/api";

function Block({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <Card>
      <h2 className="font-semibold">{title}</h2>
      {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      <div className="mt-4">{children}</div>
    </Card>
  );
}

const submit = (run: () => void) => (e: FormEvent) => {
  e.preventDefault();
  run();
};

function Profile() {
  const { user, setUser } = useAuth();
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const [form, setForm] = useState({ display_name: user!.display_name, bio: user!.bio, region: user!.region });
  const onError = (error: Error) => toast.error(error.message);
  const saved = (message: string) => (next: User) => {
    setUser(next);
    toast.success(message);
  };
  const save = useMutation({ mutationFn: () => api.put<User>("/users/profile", form), onSuccess: saved("Profile saved."), onError });
  const upload = useMutation({
    mutationFn: (picture: File) => {
      const body = new FormData();
      body.append("file", picture);
      return api.post<User>("/users/avatar", body);
    },
    onSuccess: saved("Picture updated."),
    onError,
  });
  const removePicture = useMutation({ mutationFn: () => api.delete<User>("/users/avatar"), onSuccess: saved("Picture removed."), onError });
  const options = usePreferenceOptions();

  return (
    <div className="space-y-6">
      <Block title="Profile picture">
        <div className="flex items-center gap-4">
          <div className="flex size-20 items-center justify-center overflow-hidden rounded-full bg-surface-3 text-2xl font-semibold">
            {user!.avatar_url ? <img src={user!.avatar_url} alt="Your profile picture" className="size-full object-cover" /> : user!.display_name.slice(0, 1).toUpperCase()}
          </div>
          <input
            ref={file}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            className="sr-only"
            aria-label="Choose a profile picture"
            onChange={(e) => {
              const picture = e.target.files?.[0];
              if (picture) upload.mutate(picture);
              e.target.value = "";
            }}
          />
          <Button loading={upload.isPending} onClick={() => file.current?.click()}>
            <Upload className="size-4" /> Upload
          </Button>
          {user!.avatar_url && (
            <Button variant="ghost" onClick={() => removePicture.mutate()}>
              Remove
            </Button>
          )}
        </div>
      </Block>
      <Block title="Details">
        <form className="max-w-lg space-y-4" onSubmit={submit(() => save.mutate())}>
          {!user!.is_guest && <Field label="E-mail">{(id) => <Input id={id} value={user!.email} disabled />}</Field>}
          <Field label="Display name">{(id) => <Input id={id} required maxLength={80} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />}</Field>
          <Field label="About you">{(id) => <Textarea id={id} maxLength={1000} value={form.bio} onChange={(e) => setForm({ ...form, bio: e.target.value })} />}</Field>
          <Field label="Region" hint="Used for streaming availability.">
            {(id) => <Select id={id} value={form.region} options={options.data?.countries ?? [{ value: form.region, label: form.region }]} onChange={(e) => setForm({ ...form, region: e.target.value })} />}
          </Field>
          <Button type="submit" variant="primary" loading={save.isPending}>
            Save profile
          </Button>
        </form>
      </Block>
    </div>
  );
}

function PreferenceForm({ current, options }: { current: Preferences; options: PreferenceOptions }) {
  const [draft, setDraft] = useState<Draft>(current);
  const client = useQueryClient();
  const toast = useToast();
  const update = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const save = useMutation({
    mutationFn: () => {
      const { content_type, genres, languages, countries, eras, runtime_preferences, series_preferences, style, taste_description } = draft;
      return api.put<Preferences>("/preferences", { content_type, genres, languages, countries, eras, runtime_preferences, series_preferences, style, taste_description });
    },
    onSuccess: (next) => {
      client.setQueryData(["preferences"], next);
      client.removeQueries({ predicate: (q) => ["home", "recommendations", "taste", "title-match"].includes(String(q.queryKey[0])) });
      toast.success("Preferences saved. Recommendations will follow.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const rejected = Object.entries(current.trait_overrides);
  return (
    <form className="space-y-6" onSubmit={submit(() => save.mutate())}>
      <Block title="What you watch">
        <div className="space-y-6">
          <fieldset>
            <legend className="mb-2 font-medium">Content type</legend>
            <div className="flex flex-wrap gap-2">
              {options.content_types.map((o) => (
                <Chip key={o.value} active={draft.content_type === o.value} onClick={() => update("content_type", o.value as Draft["content_type"])}>
                  {o.label}
                </Chip>
              ))}
            </div>
          </fieldset>
          <GenrePicker options={options.genres} value={draft.genres} onChange={(v) => update("genres", v)} />
          <MultiPicker legend="Languages" options={options.languages} initial={13} value={draft.languages} onChange={(v) => update("languages", v)} />
          <MultiPicker legend="Countries" options={options.countries} initial={12} value={draft.countries} onChange={(v) => update("countries", v)} />
          <MultiPicker legend="Eras" options={options.eras} value={draft.eras} onChange={(v) => update("eras", v)} />
          <MultiPicker legend="Movie length" options={options.runtimes} value={draft.runtime_preferences} onChange={(v) => update("runtime_preferences", v)} />
          <MultiPicker legend="Series" options={options.series} value={draft.series_preferences} onChange={(v) => update("series_preferences", v)} />
        </div>
      </Block>
      <Block title="Storytelling">
        <StyleQuestions questions={options.style_questions} value={draft.style} onChange={(v) => update("style", v)} />
        <div className="mt-5">
          <Field label="In your own words">{(id) => <Textarea id={id} maxLength={1000} value={draft.taste_description} onChange={(e) => update("taste_description", e.target.value)} />}</Field>
        </div>
      </Block>
      {rejected.length > 0 && (
        <Block title="Your corrections" description="Change these from the Taste Profile page.">
          <div className="flex flex-wrap gap-2">
            {rejected.map(([trait, verdict]) => (
              <Chip key={trait}>
                {options.traits.find((t) => t.value === trait)?.label ?? trait}: {verdict}
              </Chip>
            ))}
          </div>
        </Block>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" loading={save.isPending}>
          Save preferences
        </Button>
        <Button asChild variant="ghost">
          <Link to="/onboarding">Redo onboarding (favourite and disliked titles)</Link>
        </Button>
      </div>
    </form>
  );
}

function PreferencesTab() {
  const options = usePreferenceOptions();
  const current = useQuery({ queryKey: ["preferences"], queryFn: () => api.get<Preferences>("/preferences") });
  if (current.isError) return <ErrorState error={current.error} retry={() => current.refetch()} />;
  if (options.isError) return <ErrorState error={options.error} retry={() => options.refetch()} />;
  if (!current.data || !options.data) return <Skeleton className="h-96 w-full" />;
  return <PreferenceForm current={current.data} options={options.data} />;
}

function UpgradeGuest() {
  const { setUser } = useAuth();
  const toast = useToast();
  const [form, setForm] = useState({ display_name: "", email: "", password: "" });
  const upgrade = useMutation({
    mutationFn: () => api.post<User>("/auth/guest/upgrade", form),
    onSuccess: (user) => {
      setUser(user);
      toast.success("Account created. Your history came with you.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const bind = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value })),
  });
  return (
    <Block title="Keep your data" description="Create an account to sign in again later. Everything you did as a guest is kept.">
      <form className="max-w-lg space-y-4" onSubmit={submit(() => upgrade.mutate())}>
        <Field label="Display name">{(id) => <Input id={id} required maxLength={80} {...bind("display_name")} />}</Field>
        <Field label="E-mail">{(id) => <Input id={id} type="email" required {...bind("email")} />}</Field>
        <Field label="Password" hint="At least 8 characters, mixing letters with a number or symbol.">
          {(id) => <Input id={id} type="password" autoComplete="new-password" required minLength={8} {...bind("password")} />}
        </Field>
        <Button type="submit" variant="primary" loading={upgrade.isPending}>
          Create account
        </Button>
      </form>
    </Block>
  );
}

function Account() {
  const { user, setUser } = useAuth();
  const guest = !!user?.is_guest;
  const toast = useToast();
  const client = useQueryClient();
  const [passwords, setPasswords] = useState({ current_password: "", new_password: "" });
  const [confirm, setConfirm] = useState("");
  const onError = (error: Error) => toast.error(error.message);
  const change = useMutation({
    mutationFn: () => api.post<{ message: string }>("/auth/password/change", passwords),
    onSuccess: (r) => {
      toast.success(r.message);
      setPasswords({ current_password: "", new_password: "" });
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: () => api.delete("/users/account", { password: confirm }),
    onSuccess: () => {
      sessionStorage.clear();
      setUser(null as unknown as User);
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    },
    onError,
  });
  return (
    <div className="space-y-6">
      {guest && <UpgradeGuest />}
      {!guest && <Block title="Change password">
        <form className="max-w-lg space-y-4" onSubmit={submit(() => change.mutate())}>
          <Field label="Current password">{(id) => <Input id={id} type="password" autoComplete="current-password" required value={passwords.current_password} onChange={(e) => setPasswords({ ...passwords, current_password: e.target.value })} />}</Field>
          <Field label="New password" hint="At least 8 characters, mixing letters with a number or symbol.">
            {(id) => <Input id={id} type="password" autoComplete="new-password" required minLength={8} value={passwords.new_password} onChange={(e) => setPasswords({ ...passwords, new_password: e.target.value })} />}
          </Field>
          <Button type="submit" variant="primary" loading={change.isPending}>
            Change password
          </Button>
        </form>
      </Block>}
      <Block title="Your data" description="Download everything CineMind stores about you, as a JSON file.">
        <Button asChild>
          <a href="/api/users/export" download>
            <Download className="size-4" /> Export my data
          </a>
        </Button>
      </Block>
      <Block title="Delete account" description="Permanently removes your account, history, ratings, notes, lists and taste profile.">
        <Dialog title="Delete your account?" description={guest ? "This cannot be undone." : "This cannot be undone. Enter your password to confirm."} trigger={<Button variant="danger"><Trash2 className="size-4" /> Delete account</Button>}>
          <form className="space-y-4" onSubmit={submit(() => remove.mutate())}>
            {!guest && <Field label="Password">{(id) => <Input id={id} type="password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />}</Field>}
            <div className="flex justify-end">
              <Button type="submit" variant="danger" disabled={!guest && !confirm} loading={remove.isPending}>
                Permanently delete
              </Button>
            </div>
          </form>
        </Dialog>
      </Block>
    </div>
  );
}

export default function Settings() {
  useDocumentTitle("Settings");
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "profile";
  return (
    <div>
      <PageHeader title="Settings" />
      <Tabs value={tab} onChange={(value) => setParams({ tab: value })} tabs={[{ value: "profile", label: "Profile" }, { value: "preferences", label: "Preferences" }, { value: "account", label: "Account & privacy" }]}>
        {tab === "profile" && <Profile />}
        {tab === "preferences" && <PreferencesTab />}
        {tab === "account" && <Account />}
      </Tabs>
    </div>
  );
}
