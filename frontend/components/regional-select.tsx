"use client";

import { ChevronDown } from "lucide-react";
import { useId, useMemo, useRef, useState } from "react";
import countries from "@/lib/timezone-countries.json";

type Option = { value: string; label: string; detail?: string };
const zoneCountries: Record<string, string> = countries;
const regions = new Intl.DisplayNames(["en"], { type: "region" });
const languages = new Intl.DisplayNames(["en"], { type: "language" });
const locales = ("ar ar-SA bg-BG bn-BD ca-ES cs-CZ da-DK de de-AT de-CH de-DE el-GR en en-AU en-CA en-GB en-IE en-IN en-NZ en-US en-ZA es es-AR es-ES es-MX et-EE fa-IR fi-FI fil-PH fr fr-BE fr-CA fr-CH fr-FR he-IL hi-IN hr-HR hu-HU id-ID is-IS it it-IT ja ja-JP km-KH ko ko-KR lo-LA lt-LT lv-LV ms-MY my my-MM nb-NO nl nl-BE nl-NL pl-PL pt pt-BR pt-PT ro-RO ru-RU sk-SK sl-SI sr-RS sv-SE ta-IN th th-TH tr-TR uk-UA ur-PK vi-VN zh zh-CN zh-HK zh-TW").split(" ");

function timezoneOption(value: string, instant: Date): Option {
  const country = zoneCountries[value];
  const location = value.replaceAll("_", " ").replaceAll("/", " / ");
  try {
    const parts = new Intl.DateTimeFormat("en", { timeZone: value, timeZoneName: "longOffset" }).formatToParts(instant);
    const offset = parts.find(part => part.type === "timeZoneName")?.value.replace("GMT", "UTC");
    return { value, label: location, detail: [country && regions.of(country), offset].filter(Boolean).join(" · ") };
  } catch {
    return { value, label: location };
  }
}

function localeOption(value: string): Option {
  try {
    return { value, label: languages.of(value.replaceAll("_", "-")) ?? value, detail: value };
  } catch {
    return { value, label: value };
  }
}

export function RegionalSelect({ name, label, initial, kind, hint }: {
  name: string; label: string; initial: string; kind: "timezone" | "locale"; hint?: string;
}) {
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const [selected, setSelected] = useState(initial);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);
  const [above, setAbove] = useState(false);
  const options = useMemo(() => {
    const instant = new Date();
    const available = kind === "timezone"
      ? ["UTC", ...Object.keys(zoneCountries), ...(Intl.supportedValuesOf?.("timeZone") ?? [])]
      : locales;
    return Array.from(new Set([initial, ...available].filter(Boolean)))
      .map(value => kind === "timezone" ? timezoneOption(value, instant) : localeOption(value));
  }, [initial, kind]);
  const query = search.trim().toLowerCase();
  const matches = options.filter(option => `${option.value} ${option.label} ${option.detail ?? ""}`.toLowerCase().includes(query));
  const active = matches[index];
  const current = options.find(option => option.value === selected);
  function openMenu() {
    const rect = field.current?.getBoundingClientRect();
    if (rect) {
      const roomBelow = (window.visualViewport?.height ?? window.innerHeight) - rect.bottom;
      setAbove(roomBelow < 240 && rect.top > roomBelow);
    }
    setOpen(true);
    setIndex(0);
  }
  const close = () => { setOpen(false); setSearch(""); };
  function choose(option: Option) { setSelected(option.value); field.current?.focus(); close(); }
  function move(next: number) {
    const position = Math.max(0, Math.min(matches.length - 1, next));
    setIndex(position);
    document.getElementById(`${id}-option-${position}`)?.scrollIntoView({ block: "nearest" });
  }
  return <div className="form-field regional-field" onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) close();
  }}>
    <label htmlFor={id}>{label}</label>
    <input type="hidden" name={name} value={selected} />
    <div className="regional-control">
      <input id={id} ref={field} role="combobox" autoComplete="off" aria-autocomplete="list"
        aria-expanded={open} aria-controls={open ? `${id}-options` : undefined}
        aria-activedescendant={open && active ? `${id}-option-${index}` : undefined}
        aria-describedby={hint ? `${id}-hint` : undefined}
        placeholder={open ? "Search options" : "Choose an option"}
        value={open ? search : current?.label ?? ""}
        onFocus={openMenu}
        onClick={() => { if (!open) openMenu(); }}
        onChange={event => { setOpen(true); setSearch(event.target.value); setIndex(0); }}
        onKeyDown={event => {
          if (event.key === "Escape" && open) { event.preventDefault(); close(); }
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (!open) openMenu();
            else move(index + (event.key === "ArrowDown" ? 1 : -1));
          }
          if (event.key === "Enter" && open) { event.preventDefault(); if (active) choose(active); }
        }} />
      <ChevronDown size={16} aria-hidden="true" />
      {open && <div className="regional-menu" data-side={above ? "above" : "below"}>
        {!matches.length && <p role="status">No matching options.</p>}
        <ul id={`${id}-options`} role="listbox" aria-label={label}>{matches.map((option, position) =>
          <li key={option.value} id={`${id}-option-${position}`} role="option"
            className={index === position ? "highlight" : undefined} aria-selected={option.value === selected}
            onMouseDown={event => event.preventDefault()} onClick={() => choose(option)}>
            <span>{option.label}</span>{option.detail && <small>{option.detail}</small>}
          </li>)}</ul>
      </div>}
    </div>
    {hint && <small id={`${id}-hint`} className="muted">{hint}</small>}
  </div>;
}
