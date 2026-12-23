"use client";

import { Field } from "../ui";

export type Setting<K extends string> = { key: K; label: string; value: number; min: number; max: number; step: number; help: string };
export type SettingValues<K extends string> = Partial<Record<K, number>>;

/** Number fields for the settings of one run. An emptied field means the default. */
export function SettingsFields<K extends string>({ settings, onChange }: { settings: Setting<K>[]; onChange: (change: (current: SettingValues<K>) => SettingValues<K>) => void }) {
  return settings.map((s) => (
    <Field key={s.key} label={s.label} help={s.help}>
      {(p) => <input {...p} type="number" className="field" min={s.min} max={s.max} step={s.step} defaultValue={s.value} onChange={(e) => onChange((c) => ({ ...c, [s.key]: e.target.value === "" ? undefined : Number(e.target.value) }))} />}
    </Field>
  ));
}
