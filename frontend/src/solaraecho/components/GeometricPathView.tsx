import { useMemo, useState, type MouseEvent } from "react";

import type { GeographicCoordinates, PlacementTarget } from "../types";
import { formatFixed, previewGreatCircleMeters, wrapLongitude } from "../units";

export interface GeometricPathViewProps {
  tx: GeographicCoordinates | null;
  rx: GeographicCoordinates | null;
  authoritativeDistanceKm: number | null;
  placementTarget: PlacementTarget;
  onSelectPlacement: (target: PlacementTarget) => void;
  onPlaceCoordinate: (target: PlacementTarget, coords: GeographicCoordinates) => void;
}

interface Bounds {
  left: number;
  right: number;
  bottom: number;
  top: number;
}

const SVG_WIDTH = 800;
const SVG_HEIGHT = 390;

function computeBounds(tx: GeographicCoordinates, rx: GeographicCoordinates): Bounds {
  const rxLon = tx.longitude + wrapLongitude(rx.longitude - tx.longitude);
  const centerLat = (tx.latitude + rx.latitude) / 2;
  const centerLon = (tx.longitude + rxLon) / 2;
  const dy = Math.max(0.02, Math.abs(tx.latitude - rx.latitude) * 0.85);
  const dx = Math.max(0.03, Math.abs(tx.longitude - rxLon) * 0.85, dy * 1.5);
  return {
    left: centerLon - dx,
    right: centerLon + dx,
    bottom: Math.max(-90, centerLat - dy),
    top: Math.min(90, centerLat + dy),
  };
}

/**
 * Interactive geometric station-pair coordinate viewport (SE-MVP-S15, Prototype v4).
 *
 * Renders TX/RX markers and an explicitly labeled geometric connecting line
 * (never a simulated RF ray trajectory, terrain profile, or coverage map).
 */
export function GeometricPathView({
  tx,
  rx,
  authoritativeDistanceKm,
  placementTarget,
  onSelectPlacement,
  onPlaceCoordinate,
}: GeometricPathViewProps) {
  const [manualBounds, setManualBounds] = useState<Bounds | null>(null);

  const defaultBounds = useMemo<Bounds>(() => {
    if (tx && rx) {
      return computeBounds(tx, rx);
    }
    return { left: -115.35, right: -115.05, bottom: 36.02, top: 36.22 };
  }, [tx, rx]);

  const bounds = manualBounds ?? defaultBounds;

  const projectX = (lon: number) =>
    ((lon - bounds.left) / Math.max(bounds.right - bounds.left, 1e-6)) * SVG_WIDTH;
  const projectY = (lat: number) =>
    ((bounds.top - lat) / Math.max(bounds.top - bounds.bottom, 1e-6)) * SVG_HEIGHT;

  const centerLon = (bounds.left + bounds.right) / 2;
  const txLon = tx ? centerLon + wrapLongitude(tx.longitude - centerLon) : null;
  const rxLon =
    tx && rx && txLon !== null ? txLon + wrapLongitude(rx.longitude - tx.longitude) : null;

  const previewDistanceKm =
    tx && rx ? previewGreatCircleMeters(tx, rx) / 1000 : null;

  const handleSvgClick = (event: MouseEvent<SVGSVGElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return;
    }
    const relX = (event.clientX - rect.left) / rect.width;
    const relY = (event.clientY - rect.top) / rect.height;
    if (relX < 0 || relX > 1 || relY < 0 || relY > 1) {
      return;
    }
    const latitude = Number(
      Math.min(90, Math.max(-90, bounds.top - relY * (bounds.top - bounds.bottom))).toFixed(6),
    );
    const longitude = Number(
      wrapLongitude(bounds.left + relX * (bounds.right - bounds.left)).toFixed(6),
    );
    onPlaceCoordinate(placementTarget, { latitude, longitude });
  };

  const handleFitPath = () => {
    if (tx && rx) {
      setManualBounds(computeBounds(tx, rx));
    } else {
      setManualBounds(null);
    }
  };

  const lonTicks = Array.from({ length: 9 }, (_, index) => index);
  const latTicks = Array.from({ length: 7 }, (_, index) => index);

  return (
    <section className="se-panel" aria-label="Geographic workspace">
      <div className="se-toolbar">
        <div>
          <h2 style={{ margin: 0 }}>Geographic workspace</h2>
          <small className="se-muted">
            Geometric coordinate path · illustrative only, not a traced RF trajectory or terrain map
          </small>
        </div>
        <div className="se-toolbar se-toolbar--compact" style={{ marginTop: 0 }}>
          <button
            type="button"
            className={placementTarget === "tx" ? "se-btn-active" : undefined}
            aria-pressed={placementTarget === "tx"}
            onClick={() => onSelectPlacement("tx")}
          >
            Place TX
          </button>
          <button
            type="button"
            className={placementTarget === "rx" ? "se-btn-active--rx" : undefined}
            aria-pressed={placementTarget === "rx"}
            onClick={() => onSelectPlacement("rx")}
          >
            Place RX
          </button>
          <button type="button" onClick={handleFitPath}>
            Fit path
          </button>
        </div>
      </div>

      <svg
        className="se-map-svg"
        viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
        role="img"
        aria-label="Geometric coordinate grid showing TX and RX station markers and an illustrative straight geometric connecting line; not a simulated RF ray trajectory or terrain profile. Use coordinate inputs for keyboard placement."
        onClick={handleSvgClick}
      >
        <defs>
          <radialGradient id="se-map-glow">
            <stop stopColor="#254a49" />
            <stop offset="1" stopColor="#101f27" />
          </radialGradient>
        </defs>
        <rect width={SVG_WIDTH} height={SVG_HEIGHT} fill="url(#se-map-glow)" />

        {lonTicks.map((index) => {
          const x = index * 100;
          const lonLabel = wrapLongitude(
            bounds.left + ((bounds.right - bounds.left) * index) / 8,
          ).toFixed(3);
          return (
            <g key={`lon-${index}`}>
              <path d={`M${x} 0V${SVG_HEIGHT}`} stroke="#365052" strokeWidth="0.7" />
              <text x={x + 4} y={SVG_HEIGHT - 12} fill="#a4b8c5" fontSize="10">
                {lonLabel}°
              </text>
            </g>
          );
        })}

        {latTicks.map((index) => {
          const y = index * 65;
          const latLabel = (bounds.top - ((bounds.top - bounds.bottom) * index) / 6).toFixed(3);
          return (
            <g key={`lat-${index}`}>
              <path d={`M0 ${y}H${SVG_WIDTH}`} stroke="#365052" strokeWidth="0.7" />
              <text x={8} y={y + 14} fill="#a4b8c5" fontSize="10">
                {latLabel}°
              </text>
            </g>
          );
        })}

        {tx && rx && txLon !== null && rxLon !== null && (
          <line
            data-testid="geometric-path-line"
            x1={projectX(txLon)}
            y1={projectY(tx.latitude)}
            x2={projectX(rxLon)}
            y2={projectY(rx.latitude)}
            stroke="#53c9b5"
            strokeWidth="3"
            strokeDasharray="8 5"
          />
        )}

        {tx && txLon !== null && (
          <g data-testid="tx-map-marker">
            <circle cx={projectX(txLon)} cy={projectY(tx.latitude)} r="20" fill="#53c9b5" opacity="0.16" />
            <circle cx={projectX(txLon)} cy={projectY(tx.latitude)} r="6" fill="#53c9b5" stroke="#ffffff" />
            <text
              x={projectX(txLon) + 12}
              y={projectY(tx.latitude) - 10}
              fill="#53c9b5"
              fontSize="14"
              fontWeight="700"
            >
              TX
            </text>
          </g>
        )}

        {rx && rxLon !== null && (
          <g data-testid="rx-map-marker">
            <circle cx={projectX(rxLon)} cy={projectY(rx.latitude)} r="20" fill="#d9ad65" opacity="0.16" />
            <circle cx={projectX(rxLon)} cy={projectY(rx.latitude)} r="6" fill="#d9ad65" stroke="#ffffff" />
            <text
              x={projectX(rxLon) + 12}
              y={projectY(rx.latitude) - 10}
              fill="#d9ad65"
              fontSize="14"
              fontWeight="700"
            >
              RX
            </text>
          </g>
        )}
      </svg>

      <p className="se-muted" style={{ marginBottom: 0 }}>
        {authoritativeDistanceKm !== null
          ? `WGS84 geodesic separation: ${formatFixed(authoritativeDistanceKm)} km`
          : previewDistanceKm !== null
            ? `Provisional geometric preview: ${formatFixed(previewDistanceKm)} km (run prediction for authoritative WGS84 distance)`
            : "Enter valid TX and RX coordinates to preview separation."}{" "}
        · Click grid to place <strong>{placementTarget.toUpperCase()}</strong> · Geometric line
        only (not a traced RF path).
      </p>
    </section>
  );
}
