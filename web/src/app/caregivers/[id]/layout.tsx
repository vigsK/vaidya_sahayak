"use client";

import { useParams } from "next/navigation";
import type { ReactNode } from "react";
import { AppHeader } from "@/components/AppHeader";
import { DemoBar } from "@/components/DemoBar";
import { RequireSignIn } from "@/components/RequireSignIn";

/** The caregiver's app: one screen about the patient they look after, in the patient app's look. */
export default function CaregiverLayout({ children }: { children: ReactNode }) {
  const { id } = useParams<{ id: string }>();

  return (
    <RequireSignIn allow={(me) => me.role === "staff" || (me.role === "caregiver" && me.id === id)}>
    <div className="phone patient-app">
      <AppHeader />
      <DemoBar />
      <main className="p-main">{children}</main>
    </div>
    </RequireSignIn>
  );
}
