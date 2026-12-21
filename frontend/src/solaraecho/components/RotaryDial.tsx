import { useRef, type KeyboardEvent, type PointerEvent } from "react";

export interface RotaryDialProps {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  accentColor: string;
  continuous?: boolean;
  small?: boolean;
  onChange: (nextValue: number) => void;
}

const DIAL_TICKS = Array.from({ length: 30 }, (_, index) => index);

/**
 * Accessible hybrid rotary RF instrument dial (DF-017, DF-019, DF-027).
 *
 * Mirrors the geometry of the official Design Freeze dial SVG assets while
 * supporting pointer drag and full keyboard Arrow/Home/End navigation.
 */
export function RotaryDial({
  id,
  label,
  value,
  min,
  max,
  step,
  accentColor,
  continuous = false,
  small = false,
  onChange,
}: RotaryDialProps) {
  const dragRef = useRef<{ x: number; y: number; carry: number } | null>(null);
  const safeValue = Number.isFinite(value) ? value : min;

  const angle = continuous
    ? ((safeValue / Math.max(step, 1e-6)) % 60) * 6
    : -135 + (270 * (Math.min(max, Math.max(min, safeValue)) - min)) / Math.max(max - min, 1e-6);

  const nudge = (deltaSteps: number) => {
    const next = Math.min(max, Math.max(min, Number((safeValue + deltaSteps * step).toFixed(6))));
    onChange(next);
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture?.(event.pointerId);
    dragRef.current = { x: event.clientX, y: event.clientY, carry: 0 };
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) {
      return;
    }
    drag.carry += (event.clientX - drag.x + (drag.y - event.clientY)) / 5;
    drag.x = event.clientX;
    drag.y = event.clientY;
    const steps = Math.trunc(drag.carry);
    if (steps !== 0) {
      drag.carry -= steps;
      nudge(steps);
    }
  };

  const handlePointerEnd = () => {
    dragRef.current = null;
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowUp" || event.key === "ArrowRight") {
      event.preventDefault();
      nudge(1);
    } else if (event.key === "ArrowDown" || event.key === "ArrowLeft") {
      event.preventDefault();
      nudge(-1);
    } else if (event.key === "PageUp") {
      event.preventDefault();
      nudge(10);
    } else if (event.key === "PageDown") {
      event.preventDefault();
      nudge(-10);
    } else if (event.key === "Home") {
      event.preventDefault();
      onChange(min);
    } else if (event.key === "End") {
      event.preventDefault();
      onChange(max);
    }
  };

  return (
    <div
      id={id}
      className={small ? "se-dial se-dial--small" : "se-dial"}
      role="slider"
      tabIndex={0}
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={Number(safeValue.toFixed(4))}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerEnd}
      onPointerCancel={handlePointerEnd}
      onKeyDown={handleKeyDown}
    >
      <svg viewBox="0 0 100 100" aria-hidden="true">
        <circle cx="50" cy="50" r="47" fill="#0a171c" stroke="#3b555c" />
        {DIAL_TICKS.map((tick) => (
          <path
            key={tick}
            d={`M50 5V${tick % 5 === 0 ? 13 : 9}`}
            stroke="#78918f"
            transform={`rotate(${tick * 12} 50 50)`}
          />
        ))}
        <circle cx="50" cy="50" r="34" fill="#243940" stroke="#597178" strokeWidth="2" />
        <circle cx="50" cy="50" r="27" fill="#192a31" stroke="#0a171c" />
        <path
          d="M50 19V34"
          stroke={accentColor}
          strokeWidth="4"
          strokeLinecap="round"
          transform={`rotate(${angle} 50 50)`}
        />
        <circle cx="50" cy="50" r="4" fill={accentColor} />
      </svg>
    </div>
  );
}
