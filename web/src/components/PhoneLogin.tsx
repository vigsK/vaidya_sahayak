"use client";

// "Your login" on the patient's Me tab: the username + password they sign in with, here and in the Vaidya Sahayak
// phone app (the same login). Staff set the first one; the patient can change it here. Shows the current
// username, never the password (it isn't stored).

import { useId, useState, type FormEvent } from "react";
import { PasswordField, UsernameField } from "@/components/CredentialFields";
import { Icon } from "@/components/Icon";
import { ApiError } from "@/lib/api";
import { useT, type MessageKey } from "@/lib/i18n";
import { MIN_PASSWORD, MIN_USERNAME, useLogin } from "@/lib/useLogin";

export function PhoneLogin({ patientId }: { patientId: string }) {
  const { t } = useT();
  const ids = useId();
  const { current, notSet, failed, save } = useLogin(`/api/patients/${patientId}/login`);

  const [editing, setEditing] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<MessageKey | null>(null);
  const [saved, setSaved] = useState(false);

  function startEditing() {
    setUsername(current ?? "");
    setPassword("");
    setProblem(null);
    setSaved(false);
    setEditing(true);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (username.trim().length < MIN_USERNAME) return setProblem("login_short_user");
    if (password.length < MIN_PASSWORD) return setProblem("login_short_pass");
    setBusy(true);
    setProblem(null);
    try {
      await save(username.trim(), password);
      setEditing(false);
      setPassword("");
      setSaved(true);
    } catch (err) {
      setProblem(err instanceof ApiError && err.status === 409 ? "login_taken" : "login_error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby={`${ids}-title`}>
      <div className="row top">
        <Icon name="user" className="lg" />
        <div className="grow">
          <h2 id={`${ids}-title`}>{t("login_title")}</h2>
          <p className="small ink-2" style={{ margin: "4px 0 12px" }}>{t("login_sub")}</p>

          {!editing && current && (
            <p style={{ marginBottom: 12 }}>
              <span className="small muted" style={{ display: "block" }}>{t("login_username")}</span>
              <strong translate="no">{current}</strong>
            </p>
          )}
          {!editing && notSet && <p className="small muted" style={{ marginBottom: 12 }}>{t("login_none")}</p>}

          {saved && !editing && (
            <div className="callout good" role="status" style={{ marginBottom: 12 }}>
              <Icon name="check" /><p>{t("login_saved")}</p>
            </div>
          )}

          {failed && !editing && (
            <div className="callout crit" role="alert" style={{ marginBottom: 12 }}>
              <Icon name="alert" /><p>{t("load_error")}</p>
            </div>
          )}

          {editing ? (
            <form onSubmit={(e) => void submit(e)} noValidate style={{ display: "grid", gap: 12 }}>
              <UsernameField
                id={`${ids}-user`} label={t("login_username")} value={username} onChange={setUsername}
                autoComplete="off" maxLength={40}
              />
              <PasswordField
                id={`${ids}-pass`} label={current ? t("login_new_password") : t("login_password")} value={password}
                onChange={setPassword} showLabel={t("login_show")} autoComplete="new-password" maxLength={200}
                aria-describedby={`${ids}-hint`}
                hint={<span id={`${ids}-hint`} className="hint">{t("login_pass_hint", { n: MIN_PASSWORD })}</span>}
              />

              {problem && (
                <div className="callout crit" role="alert">
                  <Icon name="alert" /><p>{t(problem, { n: problem === "login_short_user" ? MIN_USERNAME : MIN_PASSWORD })}</p>
                </div>
              )}

              <div className="row" style={{ gap: 8 }}>
                <button type="submit" className="btn" disabled={busy}>{t("login_save")}</button>
                <button type="button" className="btn secondary" disabled={busy} onClick={() => setEditing(false)}>
                  {t("login_cancel")}
                </button>
              </div>
            </form>
          ) : (
            (current || notSet) && (
              <button type="button" className="btn" onClick={startEditing}>
                {current ? t("login_change") : t("login_set")}
              </button>
            )
          )}
        </div>
      </div>
    </section>
  );
}
