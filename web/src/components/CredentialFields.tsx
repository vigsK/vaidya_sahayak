"use client";

// The username and password fields of every sign-in and "set a login" form. Each form passes its own
// autoComplete (password managers go by it) and length limit.

import { useState, type InputHTMLAttributes, type ReactNode } from "react";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "type" | "value" | "onChange"> & {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
};

export function UsernameField({ id, label, value, onChange, ...input }: Props) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id} type="text" value={value} onChange={(e) => onChange(e.target.value)}
        autoCapitalize="none" autoCorrect="off" spellCheck={false} required {...input}
      />
    </div>
  );
}

export function PasswordField({
  id, label, value, onChange, showLabel, hint, action, ...input
}: Props & {
  showLabel?: string;   // hides the password behind a checkbox with this label; without it the text is always shown
  hint?: ReactNode;     // goes under the input
  action?: ReactNode;   // goes beside the input
}) {
  const [show, setShow] = useState(false);
  const field = (
    <input
      id={id} type={showLabel && !show ? "password" : "text"} value={value} onChange={(e) => onChange(e.target.value)}
      autoCapitalize="none" autoCorrect="off" spellCheck={false} required {...input}
    />
  );
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {action ? <div className="row" style={{ gap: 8 }}>{field}{action}</div> : field}
      {hint}
      {showLabel && (
        <label className="small row" style={{ gap: 8, fontWeight: 400 }}>
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
          {showLabel}
        </label>
      )}
    </div>
  );
}
