/**
 * Canonical scientific unit helpers and provisional UI preview utilities (DF-044, DF-046).
 *
 * Backend WGS84 geodesic and propagation calculations are authoritative; local
 * distance/curve helpers exist only for interactive coordinate preview and the
 * hypothetical distance explorer.
 */

import type { GeographicCoordinates } from "./types";

export const SPEED_OF_LIGHT_M_S = 299_792_458;
const MEAN_EARTH_RADIUS_M = 6_371_008.7714;

export function wattsToDbm(powerWatts: number): number {
  if (!Number.isFinite(powerWatts) || powerWatts <= 0) {
    throw new RangeError("Transmit power in watts must be finite and strictly positive.");
  }
  return 10 * Math.log10(powerWatts * 1000);
}

export function dbmToWatts(powerDbm: number): number {
  if (!Number.isFinite(powerDbm)) {
    throw new RangeError("Power in dBm must be finite.");
  }
  return Math.pow(10, (powerDbm - 30) / 10);
}

export function wrapLongitude(longitude: number): number {
  const wrapped = ((((longitude + 180) % 360) + 360) % 360) - 180;
  return wrapped === -180 && longitude > 0 ? 180 : wrapped;
}

export function coordinatesAreCoincident(
  a: GeographicCoordinates,
  b: GeographicCoordinates,
): boolean {
  if (a.latitude !== b.latitude) {
    return false;
  }
  if (Math.abs(a.latitude) === 90) {
    return true;
  }
  if (a.longitude === b.longitude) {
    return true;
  }
  return Math.abs(a.longitude) === 180 && Math.abs(b.longitude) === 180;
}

/**
 * Provisional great-circle preview distance in meters for live map pointer feedback.
 * Authoritative WGS84 ellipsoidal distance is returned by POST /api/v1/solaraecho/predict.
 */
export function previewGreatCircleMeters(
  origin: GeographicCoordinates,
  destination: GeographicCoordinates,
): number {
  if (coordinatesAreCoincident(origin, destination)) {
    return 0;
  }
  const rad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = rad(destination.latitude - origin.latitude);
  const dLon = rad(wrapLongitude(destination.longitude - origin.longitude));
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(rad(origin.latitude)) *
      Math.cos(rad(destination.latitude)) *
      Math.sin(dLon / 2) ** 2;
  return MEAN_EARTH_RADIUS_M * 2 * Math.asin(Math.sqrt(Math.min(1, Math.max(0, h))));
}

/**
 * Analytical FSPL curve helper used strictly for the hypothetical distance explorer.
 */
export function previewFsplDb(frequencyMhz: number, distanceM: number): number {
  return 20 * Math.log10((4 * Math.PI * distanceM * frequencyMhz * 1e6) / SPEED_OF_LIGHT_M_S);
}

/**
 * Analytical log-distance mean curve helper used strictly for the hypothetical distance explorer.
 */
export function previewLogDistanceMeanDb(
  distanceM: number,
  referenceDistanceM: number,
  referenceLossDb: number,
  exponent: number,
): number {
  return referenceLossDb + 10 * exponent * Math.log10(distanceM / referenceDistanceM);
}

export function formatFixed(value: number, digits = 2): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return value.toFixed(digits);
}
