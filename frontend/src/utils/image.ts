const SAFE_IMAGE_DATA_URI_RE = /^data:image\/(png|jpeg|webp|gif);base64,/i;

export const ALLOWED_IMAGE_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

export function isSafeImageDataUri(value: string): boolean {
  return SAFE_IMAGE_DATA_URI_RE.test(value);
}

/**
 * Detect image MIME type from raw base64 magic header bytes.
 * Mirrors backend `_is_supported_image_bytes` for PNG, JPEG, GIF, and WebP.
 */
export function detectImageMimeFromBase64(b64: string): string {
  const prefix = b64.slice(0, 16);
  if (prefix.length >= 8) {
    try {
      const paddedLen = Math.floor(prefix.length / 4) * 4;
      const binary = atob(prefix.slice(0, paddedLen));
      if (
        binary.length >= 8 &&
        binary.charCodeAt(0) === 0x89 &&
        binary.slice(1, 4) === "PNG" &&
        binary.charCodeAt(4) === 0x0d &&
        binary.charCodeAt(5) === 0x0a &&
        binary.charCodeAt(6) === 0x1a &&
        binary.charCodeAt(7) === 0x0a
      ) {
        return "image/png";
      }
      if (
        binary.length >= 3 &&
        binary.charCodeAt(0) === 0xff &&
        binary.charCodeAt(1) === 0xd8 &&
        binary.charCodeAt(2) === 0xff
      ) {
        return "image/jpeg";
      }
      if (binary.startsWith("GIF87a") || binary.startsWith("GIF89a")) {
        return "image/gif";
      }
      if (
        binary.length >= 12 &&
        binary.startsWith("RIFF") &&
        binary.slice(8, 12) === "WEBP"
      ) {
        return "image/webp";
      }
    } catch {
      // Fall through to prefix heuristics / default
    }
  }
  if (b64.startsWith("/9j/")) return "image/jpeg";
  if (b64.startsWith("R0lGODlh") || b64.startsWith("R0lGODdh")) return "image/gif";
  if (b64.startsWith("UklGR")) return "image/webp";
  return "image/png";
}

export function toAvatarDataUri(b64: string | null): string | null {
  if (!b64) return null;
  const trimmed = b64.trim();
  if (!trimmed) return null;
  if (/^data:/i.test(trimmed)) {
    return SAFE_IMAGE_DATA_URI_RE.test(trimmed) ? trimmed : null;
  }
  const mime = detectImageMimeFromBase64(trimmed);
  return `data:${mime};base64,${trimmed}`;
}
