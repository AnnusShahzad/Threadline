import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  USERNAME_PLATFORMS,
  normalizeProfileUrl,
  platformIconDataUrl,
  type UsernamePlatformId,
  type UsernamePlatformSelection,
} from "../platforms";
import "../styles/platforms.css";

export type UsernamePlatformPickerProps = {
  value: UsernamePlatformSelection | null;
  onChange(value: UsernamePlatformSelection): void;
};

type IconStyle = React.CSSProperties & { "--platform-icon": string };

function iconStyle(dataUrl: string): IconStyle {
  return { "--platform-icon": `url("${dataUrl}")` };
}

/**
 * Platform identity picker.
 *
 * Known platforms store their stable id and no URL. Custom platforms store the
 * normalized profile URL so the analyst keeps the site they typed.
 */
export function UsernamePlatformPicker({
  value,
  onChange,
}: UsernamePlatformPickerProps): React.ReactElement {
  const groupName = useId();
  const [search, setSearch] = useState("");
  const [customUrl, setCustomUrl] = useState(value?.profileUrl ?? "");
  const [error, setError] = useState<string | null>(null);
  const emittedUrl = useRef<string | null>(value?.profileUrl ?? null);

  useEffect(() => {
    if (value?.platform !== "custom" || value.profileUrl === emittedUrl.current) {
      return;
    }
    emittedUrl.current = value.profileUrl;
    setCustomUrl(value.profileUrl ?? "");
  }, [value]);

  const known = useMemo(() => {
    const text = search.trim().toLowerCase();
    return USERNAME_PLATFORMS.filter(
      (platform) =>
        platform.id !== "custom" &&
        (text === "" ||
          platform.label.toLowerCase().includes(text) ||
          platform.id.includes(text)),
    );
  }, [search]);

  const select = (platform: UsernamePlatformId): void => {
    setError(null);
    setCustomUrl("");
    emittedUrl.current = null;
    onChange({ platform, profileUrl: null });
  };

  const editCustomUrl = (text: string): void => {
    setCustomUrl(text);
    const trimmed = text.trim();
    if (trimmed === "") {
      setError(null);
      emittedUrl.current = null;
      onChange({ platform: "custom", profileUrl: null });
      return;
    }
    const normalized = normalizeProfileUrl(trimmed);
    if (normalized === null) {
      setError("Enter a valid web address, such as https://example.com/handle.");
      return;
    }
    setError(null);
    emittedUrl.current = normalized;
    onChange({ platform: "custom", profileUrl: normalized });
  };

  const selected = value?.platform ?? null;

  return (
    <div className="platform-picker">
      <label className="field">
        Search platforms
        <input
          type="search"
          value={search}
          placeholder="GitHub, GitLab, X…"
          onChange={(event) => setSearch(event.target.value)}
          autoComplete="off"
        />
      </label>
      <fieldset className="platform-picker__group">
        <legend className="platform-picker__legend">Platform</legend>
        {known.length === 0 ? (
          <p className="platform-picker__empty">No platform matches that search.</p>
        ) : (
          <ul className="platform-picker__list">
            {known.map((platform) => (
              <li key={platform.id}>
                <label
                  className="platform-picker__option"
                  data-selected={selected === platform.id ? "true" : "false"}
                >
                  <input
                    type="radio"
                    name={groupName}
                    value={platform.id}
                    checked={selected === platform.id}
                    onChange={() => select(platform.id)}
                  />
                  <span
                    className="platform-picker__icon"
                    style={iconStyle(platform.iconDataUrl)}
                    aria-hidden="true"
                  />
                  <span>{platform.label}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
        <label
          className="platform-picker__option platform-picker__option--custom"
          data-selected={selected === "custom" ? "true" : "false"}
        >
          <input
            type="radio"
            name={groupName}
            value="custom"
            checked={selected === "custom"}
            onChange={() => select("custom")}
          />
          <span
            className="platform-picker__icon"
            style={iconStyle(platformIconDataUrl("custom"))}
            aria-hidden="true"
          />
          <span>Other site</span>
        </label>
      </fieldset>
      {selected === "custom" ? (
        <div className="platform-picker__custom">
          <label className="field">
            Profile URL
            <input
              type="url"
              value={customUrl}
              placeholder="https://example.com/handle"
              onChange={(event) => editCustomUrl(event.target.value)}
              aria-invalid={error === null ? undefined : true}
              aria-describedby={error === null ? undefined : `${groupName}-error`}
              autoComplete="off"
            />
          </label>
          {error !== null ? (
            <p className="platform-picker__error" id={`${groupName}-error`} role="alert">
              {error}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
