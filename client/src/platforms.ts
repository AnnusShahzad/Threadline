/** Username platform identity: known platforms, labels, and theme-safe icons. */

import {
  siDiscord,
  siDocker,
  siFacebook,
  siGithub,
  siGitlab,
  siGoogle,
  siInstagram,
  siNpm,
  siPypi,
  siReddit,
  siStackoverflow,
  siSteam,
  siTelegram,
  siTiktok,
  siTwitch,
  siX,
  siYoutube,
} from "simple-icons";
import type { SimpleIcon } from "simple-icons";

export type UsernamePlatformId =
  | "github"
  | "gitlab"
  | "google"
  | "facebook"
  | "instagram"
  | "linkedin"
  | "x"
  | "reddit"
  | "telegram"
  | "tiktok"
  | "youtube"
  | "stackoverflow"
  | "discord"
  | "twitch"
  | "steam"
  | "pypi"
  | "npm"
  | "dockerhub"
  | "custom";

export type UsernamePlatformSelection = {
  platform: UsernamePlatformId;
  profileUrl: string | null;
};

export type UsernamePlatformDescriptor = {
  id: UsernamePlatformId;
  label: string;
  /** Simple Icons export name, or null when the brand ships no mark. */
  simpleIcon: string | null;
  /** Sanitized SVG data URL, ready for an image or a CSS mask. */
  iconDataUrl: string;
};

type IconSource = { name: string; icon: SimpleIcon };

/**
 * Brands without a Simple Icons mark fall back to the generic icon.
 *
 * Simple Icons ships no LinkedIn mark and no Docker Hub mark, so LinkedIn uses
 * the generic icon and Docker Hub reuses the Docker mark.
 */
const ICON_SOURCES: Partial<Record<UsernamePlatformId, IconSource>> = {
  github: { name: "siGithub", icon: siGithub },
  gitlab: { name: "siGitlab", icon: siGitlab },
  google: { name: "siGoogle", icon: siGoogle },
  facebook: { name: "siFacebook", icon: siFacebook },
  instagram: { name: "siInstagram", icon: siInstagram },
  x: { name: "siX", icon: siX },
  reddit: { name: "siReddit", icon: siReddit },
  telegram: { name: "siTelegram", icon: siTelegram },
  tiktok: { name: "siTiktok", icon: siTiktok },
  youtube: { name: "siYoutube", icon: siYoutube },
  stackoverflow: { name: "siStackoverflow", icon: siStackoverflow },
  discord: { name: "siDiscord", icon: siDiscord },
  twitch: { name: "siTwitch", icon: siTwitch },
  steam: { name: "siSteam", icon: siSteam },
  pypi: { name: "siPypi", icon: siPypi },
  npm: { name: "siNpm", icon: siNpm },
  dockerhub: { name: "siDocker", icon: siDocker },
};

const LABELS: Record<UsernamePlatformId, string> = {
  github: "GitHub",
  gitlab: "GitLab",
  google: "Google",
  facebook: "Facebook",
  instagram: "Instagram",
  linkedin: "LinkedIn",
  x: "X",
  reddit: "Reddit",
  telegram: "Telegram",
  tiktok: "TikTok",
  youtube: "YouTube",
  stackoverflow: "Stack Overflow",
  discord: "Discord",
  twitch: "Twitch",
  steam: "Steam",
  pypi: "PyPI",
  npm: "npm",
  dockerhub: "Docker Hub",
  custom: "Custom",
};

/** Mirrors Lucide's at-sign icon, used where a brand ships no Simple Icons mark. */
export const GENERIC_PLATFORM_ICON_SVG =
  '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"/></svg>';

export const USERNAME_PLATFORM_LABELS: Readonly<Record<UsernamePlatformId, string>> = LABELS;

const PLATFORM_IDS = Object.keys(LABELS) as UsernamePlatformId[];

function buildSimpleIconNames(): Record<UsernamePlatformId, string | null> {
  const names = {} as Record<UsernamePlatformId, string | null>;
  for (const id of PLATFORM_IDS) {
    names[id] = ICON_SOURCES[id]?.name ?? null;
  }
  return names;
}

export const USERNAME_PLATFORM_SIMPLE_ICONS: Readonly<
  Record<UsernamePlatformId, string | null>
> = buildSimpleIconNames();

/**
 * Strip script tags, event handlers, and javascript links from SVG markup.
 *
 * The input is trusted build-time Simple Icons data, not user markup; the
 * sanitizer stays as defense in depth for the data URL it produces.
 */
export function sanitizeSvg(svg: string): string {
  return svg
    .replace(/<script[\s\S]*?<\/script>/gi, "")
    .replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, "")
    .replace(/javascript:/gi, "");
}

/** Encode SVG markup as a data URL that carries no executable content. */
export function svgDataUrl(svg: string): string {
  return `data:image/svg+xml,${encodeURIComponent(sanitizeSvg(svg))}`;
}

/** Icon data URL for one platform, generic mark when no brand mark exists. */
export function platformIconDataUrl(platform: UsernamePlatformId): string {
  const source = ICON_SOURCES[platform];
  return source === undefined ? svgDataUrl(GENERIC_PLATFORM_ICON_SVG) : svgDataUrl(source.icon.svg);
}

/** Lowercase stable platform id, or null when the text names no known platform. */
export function normalizePlatformId(value: string): UsernamePlatformId | null {
  const candidate = value.trim().toLowerCase().replace(/[\s_-]+/g, "");
  return PLATFORM_IDS.includes(candidate as UsernamePlatformId)
    ? (candidate as UsernamePlatformId)
    : null;
}

/** Normalize a custom profile URL, or null when it is empty or malformed. */
export function normalizeProfileUrl(value: string): string | null {
  const trimmed = value.trim();
  if (trimmed === "") {
    return null;
  }
  const candidate = /^[a-z][a-z0-9+.-]*:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  let url: URL;
  try {
    url = new URL(candidate);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    return null;
  }
  if (url.hostname === "") {
    return null;
  }
  return url.toString();
}

export const USERNAME_PLATFORMS: readonly UsernamePlatformDescriptor[] = PLATFORM_IDS.map(
  (id) => ({
    id,
    label: LABELS[id],
    simpleIcon: ICON_SOURCES[id]?.name ?? null,
    iconDataUrl: platformIconDataUrl(id),
  }),
);
