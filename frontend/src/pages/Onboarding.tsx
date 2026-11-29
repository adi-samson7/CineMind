import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, ArrowRight, Check } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { Button } from "@/components/common/Button";
import { Chip, ErrorState, Logo, Skeleton, Textarea } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import {
  emptyDraft,
  GenrePicker,
  MultiPicker,
  StyleQuestions,
  TitlePicker,
  usePreferenceOptions,
  type Draft,
} from "@/components/recommendations/PreferenceFields";
import { useAuth } from "@/hooks/useAuth";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { TitleCard, User } from "@/types/api";
import { cn } from "@/utils/format";

const STEPS = [
  { title: "What do you like to watch?", optional: false },
  { title: "Languages and countries", optional: true },
  { title: "Titles you already love", optional: false },
  { title: "Anything you disliked?", optional: true },
  { title: "Fine-tune your taste", optional: true },
];

export default function Onboarding() {
  useDocumentTitle("Welcome");
  const options = usePreferenceOptions();
  const { user, setUser } = useAuth();
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Draft>({ ...emptyDraft, region: user?.region ?? "IN" });
  const [loved, setLoved] = useState<TitleCard[]>([]);
  const [disliked, setDisliked] = useState<TitleCard[]>([]);
  const navigate = useNavigate();
  const client = useQueryClient();
  const toast = useToast();
  const update = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((d) => ({ ...d, [key]: value }));

  const finish = useMutation({
    mutationFn: async () => {
      await api.post("/preferences/onboarding", {
        ...draft,
        loved_title_ids: loved.map((t) => t.id),
        disliked_title_ids: disliked.map((t) => t.id),
      });
      return api.get<User>("/auth/me");
    },
    onSuccess: (me) => {
      client.removeQueries({ predicate: (q) => !["me", "preference-options"].includes(String(q.queryKey[0])) });
      setUser(me);
      navigate("/", { replace: true });
    },
    onError: (error: Error) => toast.error(error.message),
  });

  const last = step === STEPS.length - 1;
  const data = options.data;

  return (
    <div className="mx-auto flex min-h-screen max-w-4xl flex-col px-4 py-6">
      <header className="flex items-center justify-between">
        <Logo />
        <Button variant="ghost" size="sm" onClick={() => finish.mutate()} loading={finish.isPending}>
          Finish now
        </Button>
      </header>
      <div className="mt-6 flex gap-1.5" role="progressbar" aria-valuemin={1} aria-valuemax={STEPS.length} aria-valuenow={step + 1} aria-label="Onboarding progress">
        {STEPS.map((s, i) => (
          <span key={s.title} className={cn("h-1 flex-1 rounded-full", i <= step ? "bg-accent" : "bg-surface-3")} />
        ))}
      </div>
      <p className="mt-5 text-xs text-faint">
        Step {step + 1} of {STEPS.length}
        {STEPS[step].optional && " · optional"}
      </p>
      <h1 className="mt-1 text-2xl font-semibold md:text-3xl">{STEPS[step].title}</h1>

      <main className="flex-1 py-6">
        {options.isError && <ErrorState error={options.error} retry={() => options.refetch()} />}
        {options.isPending && <Skeleton className="h-64 w-full" />}
        {data && (
          <AnimatePresence mode="wait">
            <motion.div key={step} initial={{ opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -16 }} transition={{ duration: 0.18 }} className="space-y-7">
              {step === 0 && (
                <>
                  <fieldset>
                    <legend className="mb-2 font-medium">Movies, series or both?</legend>
                    <div className="flex flex-wrap gap-2">
                      {data.content_types.map((o) => (
                        <Chip key={o.value} className="py-1.5 text-sm" active={draft.content_type === o.value} onClick={() => update("content_type", o.value as Draft["content_type"])}>
                          {o.label}
                        </Chip>
                      ))}
                    </div>
                  </fieldset>
                  <GenrePicker options={data.genres} value={draft.genres} onChange={(v) => update("genres", v)} />
                </>
              )}
              {step === 1 && (
                <>
                  <MultiPicker legend="Languages you enjoy" options={data.languages} initial={13} value={draft.languages} onChange={(v) => update("languages", v)} />
                  <MultiPicker legend="Film and television industries" options={data.countries} initial={12} value={draft.countries} onChange={(v) => update("countries", v)} />
                </>
              )}
              {step === 2 && (
                <>
                  <p className="text-sm text-muted">Pick a few you really enjoyed. This shapes your first recommendations more than anything else.</p>
                  <TitlePicker label="Search for movies and series you love" selected={loved} onChange={setLoved} excluded={disliked.map((t) => t.id)} />
                </>
              )}
              {step === 3 && (
                <TitlePicker label="Search for titles you did not enjoy" selected={disliked} onChange={setDisliked} excluded={loved.map((t) => t.id)} />
              )}
              {step === 4 && (
                <>
                  <MultiPicker legend="Eras" hint="Leave empty for no preference." options={data.eras} value={draft.eras} onChange={(v) => update("eras", v)} />
                  <MultiPicker legend="Movie length" options={data.runtimes} value={draft.runtime_preferences} onChange={(v) => update("runtime_preferences", v)} />
                  <MultiPicker legend="Series" options={data.series} value={draft.series_preferences} onChange={(v) => update("series_preferences", v)} />
                  <StyleQuestions questions={data.style_questions} value={draft.style} onChange={(v) => update("style", v)} />
                  <div>
                    <label htmlFor="taste" className="mb-2 block font-medium">
                      In your own words
                    </label>
                    <Textarea id="taste" maxLength={1000} placeholder="For example: intelligent science fiction with flawed, believable characters" value={draft.taste_description} onChange={(e) => update("taste_description", e.target.value)} />
                  </div>
                </>
              )}
            </motion.div>
          </AnimatePresence>
        )}
      </main>

      <footer className="sticky bottom-0 -mx-4 flex items-center justify-between border-t border-line bg-bg px-4 py-4">
        <Button variant="ghost" disabled={step === 0} onClick={() => setStep((s) => s - 1)}>
          <ArrowLeft className="size-4" /> Back
        </Button>
        <span className="text-xs text-faint" role="status">
          {loved.length > 0 && `${loved.length} loved`}
        </span>
        {last ? (
          <Button variant="primary" loading={finish.isPending} onClick={() => finish.mutate()}>
            <Check className="size-4" /> Show my recommendations
          </Button>
        ) : (
          <Button variant="primary" onClick={() => setStep((s) => s + 1)}>
            {STEPS[step].optional ? "Next" : "Continue"} <ArrowRight className="size-4" />
          </Button>
        )}
      </footer>
    </div>
  );
}
