import { Icon } from "@/components/Icon";
import { LangSwitch } from "@/components/LangSwitch";

/** The top bar of the patient's and the family's screens. */
export function AppHeader() {
  return (
    <header className="p-head">
      <span className="row" style={{ gap: 10 }}>
        <span className="brand-mark" style={{ width: 36, height: 36, borderRadius: 12 }}><Icon name="mic" /></span>
        <strong translate="no">Vaidya Sahayak</strong>
      </span>
      <LangSwitch />
    </header>
  );
}
