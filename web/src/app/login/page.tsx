"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useId, useState, type FormEvent } from "react";
import { PasswordField, UsernameField } from "@/components/CredentialFields";
import { Icon } from "@/components/Icon";
import { LangSwitch } from "@/components/LangSwitch";
import { Loading } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useStartDemo } from "@/lib/demo";
import { afterSignIn, signIn, useIdentity } from "@/lib/identity";
import { useT, type MessageKey } from "@/lib/i18n";

function SignIn() {
  const me = useIdentity();
  const router = useRouter();
  const next = useSearchParams().get("next");
  const { t } = useT();
  const ids = useId();
  const demo = useStartDemo();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<MessageKey | null>(null);

  // Someone already signed in goes straight to their page (this is what an installed app opens).
  useEffect(() => {
    if (me) router.replace(afterSignIn(me, next));
  }, [me, next, router]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!username.trim() || !password) return setProblem("signin_wrong");
    setBusy(true);
    setProblem(null);
    try {
      const who = await signIn(username.trim(), password);
      router.replace(afterSignIn(who, next));
    } catch (err) {
      setProblem(err instanceof ApiError ? (err.status === 429 ? "signin_paused" : err.status === 401 ? "signin_wrong"
        : "signin_error") : "signin_error");
      setBusy(false);
    }
  }

  if (me === undefined || me) return <div className="welcome"><Loading /></div>;

  return (
    <main className="welcome">
      <div className="row between">
        <Link href="/" className="brand-mark" aria-label="Vaidya Sahayak home"><Icon name="mic" /></Link>
        <LangSwitch />
      </div>
      <h1>{t("signin_title")}</h1>
      <p className="ink-2" style={{ marginBottom: 24 }}>{t("signin_sub")}</p>

      <form className="card" onSubmit={(e) => void submit(e)} noValidate style={{ display: "grid", gap: 16 }}>
        <UsernameField
          id={`${ids}-user`} label={t("login_username")} value={username} onChange={setUsername}
          name="username" autoComplete="username" maxLength={200} autoFocus
        />
        <PasswordField
          id={`${ids}-pass`} label={t("login_password")} value={password} onChange={setPassword}
          showLabel={t("login_show")} name="password" autoComplete="current-password" maxLength={200}
        />

        {problem && (
          <div className="callout crit" role="alert">
            <Icon name="alert" /><p>{t(problem)}</p>
          </div>
        )}

        <button type="submit" className="btn block" disabled={busy}>{t("signin_btn")}</button>
        <p className="small muted" style={{ margin: 0 }}>{t("signin_forgot")}</p>
      </form>

      <div className="card" style={{ marginTop: 16 }}>
        <p className="ink-2" style={{ margin: "0 0 12px" }}>{t("signin_no_account")}</p>
        <div className="row wrap" style={{ gap: 8 }}>
          <button type="button" className="btn secondary" disabled={demo.busy} onClick={() => void demo.start()}>
            <Icon name="mic" />{t(demo.busy ? "demo_opening" : "demo_try")}
          </button>
          <Link href="/#access" className="btn ghost">{t("signin_request_access")}</Link>
        </div>
        {demo.problem && (
          <div className="callout crit" role="alert" style={{ marginTop: 12 }}>
            <Icon name="alert" /><p>{t(demo.problem)}</p>
          </div>
        )}
      </div>
    </main>
  );
}

export default function LoginPage() {
  // useSearchParams needs a Suspense boundary in a statically rendered page.
  return (
    <Suspense fallback={<div className="welcome"><Loading /></div>}>
      <SignIn />
    </Suspense>
  );
}
