import type { Entity } from "../api/types";
import {
  USERNAME_PLATFORM_SIMPLE_ICONS,
  normalizePlatformId,
  platformIconDataUrl,
} from "../platforms.ts";
import { iconDataUrl } from "./icons.ts";

/** Brand icon data URLs by platform and colour; one entry per pair. */
const brandIconCache = new Map<string, string>();

/** Brand marks already built, keyed by platform and colour. */
export const platformBrandIconCache: ReadonlyMap<string, string> = brandIconCache;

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
  const url = `data:image/svg+xml,${encodeURIComponent(
    svg.replace("<svg ", `<svg fill="${colour}" `),
  )}`;
  brandIconCache.set(key, url);
  return url;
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
