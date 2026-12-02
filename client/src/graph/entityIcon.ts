import type { Entity } from "../api/types";
import {
  USERNAME_PLATFORM_SIMPLE_ICONS,
  normalizePlatformId,
  platformIconDataUrl,
} from "../platforms.ts";
import { iconDataUrl } from "./icons.ts";

/** Brand icon data URLs by platform and colour; one entry per pair. */
const brandIconCache = new Map<string, string>();

/** Brand mark of one platform, tinted to the graph palette. */
function platformBrandIcon(platform: string, colour: string): string | null {
  const id = normalizePlatformId(platform);
  if (id === null) {
    return null;
  }
  if (USERNAME_PLATFORM_SIMPLE_ICONS[id] === null) {
    return null;
  }
  const key = `${id}|${colour}`;
  const cached = brandIconCache.get(key);
  if (cached !== undefined) {
    return cached;
  }
  const svg = decodeURIComponent(
    platformIconDataUrl(id).replace(/^data:image\/svg\+xml,/, ""),
  );
  // Simple Icons ships viewBox only; without explicit dimensions the canvas
  // renderer reads a 150px intrinsic size and draws the mark small and off-centre.
  const url = `data:image/svg+xml,${encodeURIComponent(
    svg.replace("<svg ", `<svg fill="${colour}" width="24" height="24" `),
  )}`;
  brandIconCache.set(key, url);
  return url;
}

/** Person photo stored as a data URL, or null when the type icon should be used. */
export function personPhotoUrl(
  entity: Pick<Entity, "type" | "properties">,
): string | null {
  if (entity.type !== "person") {
    return null;
  }
  const photo = entity.properties.image;
  return typeof photo === "string" && photo.startsWith("data:image/") ? photo : null;
}

/**
 * Icon of one entity: its platform brand first, then the entity type, then the
 * generic fallback that the type icon already carries.
 */
export function entityIconDataUrl(
  entity: Pick<Entity, "type" | "properties">,
  declaredIcon: string | undefined,
  colour: string,
): string {
  if (entity.type === "username") {
    const platform = entity.properties.platform;
    if (typeof platform === "string") {
      const brand = platformBrandIcon(platform, colour);
      if (brand !== null) {
        return brand;
      }
    }
  }
  return iconDataUrl(entity.type, declaredIcon, colour);
}
