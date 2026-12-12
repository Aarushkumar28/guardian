import { useEffect, useRef } from "react";
import { cash } from "./api";

export function MarkedAmount({ value }: { value: number }) {
  const label = useRef<HTMLSpanElement>(null);
  const previous = useRef(value);
  useEffect(() => {
    const el = label.current;
    const from = previous.current;
    previous.current = value;
    if (
      !el ||
      from === value ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      return;
    const start = performance.now();
    let handle = 0;
    function update(now: number) {
      const t = Math.min(1, (now - start) / 260);
      if (el) el.textContent = cash(from + (value - from) * t);
      if (t < 1) handle = requestAnimationFrame(update);
    }
    handle = requestAnimationFrame(update);
    return () => cancelAnimationFrame(handle);
  }, [value]);
  return (
    <span aria-label={cash(value)}>
      <span ref={label} aria-hidden="true">
        {cash(value)}
      </span>
    </span>
  );
}
