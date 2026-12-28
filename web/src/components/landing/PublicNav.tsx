import Link from "next/link";
import type { ReactNode } from "react";
import { Mic } from "./Mic";
import s from "./landing.module.css";

/** The header of the public pages: the logo, the page's own links (children) and its buttons. */
export function PublicNav({ children, actions }: { children?: ReactNode; actions: ReactNode }) {
  return (
    <header className={s.in}>
      <nav className={s.nav} aria-label="Main">
        <Link className={s.logo} href="/"><span className={s.logoMark}><Mic /></span><span translate="no">Vaidya Sahayak</span></Link>
        {children}
        <div className={s.acts}>{actions}</div>
      </nav>
    </header>
  );
}
