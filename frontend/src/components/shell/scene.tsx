"use client";

import { useEffect, useRef } from "react";
import { cx } from "@/lib/cx";
import { useReducedMotion } from "@/lib/hooks";

type Petal = { x: number; y: number; size: number; speed: number; sway: number; phase: number; turn: number; tint: string };
const TINTS = ["#ffb0d2", "#ef7db5", "#d9539b", "#ffd18a"];

/** A few petals crossing the landscape. Stops when hidden or when motion is reduced. */
function Petals() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const still = useReducedMotion();
  useEffect(() => {
    const element = canvas.current;
    const ink = element?.getContext("2d");
    if (!element || !ink || still) return;
    let frame = 0;
    let last = performance.now();
    let width = 0;
    let height = 0;
    const petals: Petal[] = Array.from({ length: 16 }, () => ({
      x: Math.random(), y: Math.random(), size: 2.4 + Math.random() * 3.4, speed: 0.012 + Math.random() * 0.018,
      sway: 0.004 + Math.random() * 0.01, phase: Math.random() * 6.3, turn: 0.3 + Math.random() * 0.8, tint: TINTS[Math.floor(Math.random() * TINTS.length)]!,
    }));
    const resize = () => {
      const ratio = Math.min(2, window.devicePixelRatio);
      width = element.clientWidth;
      height = element.clientHeight;
      element.width = width * ratio;
      element.height = height * ratio;
      ink.setTransform(ratio, 0, 0, ratio, 0, 0);
    };
    const draw = (now: number) => {
      const seconds = Math.min(0.05, (now - last) / 1000);
      last = now;
      ink.clearRect(0, 0, width, height);
      for (const p of petals) {
        p.y += p.speed * seconds;
        p.x -= p.speed * 0.8 * seconds + Math.sin(now / 1700 + p.phase) * p.sway * seconds;
        if (p.y > 1.03 || p.x < -0.03) Object.assign(p, { y: -0.03 + Math.random() * 0.3, x: 0.5 + Math.random() * 0.55 });
        ink.save();
        ink.translate(p.x * width, p.y * height);
        ink.rotate(now / 1000 * p.turn + p.phase);
        ink.scale(1, 0.45 + 0.4 * Math.sin(now / 900 + p.phase));
        ink.globalAlpha = 0.75 * Math.max(0, 1 - p.y);
        ink.fillStyle = p.tint;
        ink.beginPath();
        ink.ellipse(0, 0, p.size, p.size * 0.62, 0, 0, Math.PI * 2);
        ink.fill();
        ink.restore();
      }
      frame = requestAnimationFrame(draw);
    };
    const toggle = () => {
      cancelAnimationFrame(frame);
      if (!document.hidden) {
        last = performance.now();
        frame = requestAnimationFrame(draw);
      }
    };
    resize();
    toggle();
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", toggle);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", toggle);
    };
  }, [still]);
  return <canvas ref={canvas} className="absolute inset-0 h-full w-full" />;
}

/**
 * The landscape behind the interface, in layers: far view, foreground with a
 * slight parallax, light that fades it into the plum page, and petals.
 */
export function Scene({ quiet }: { quiet: boolean }) {
  const front = useRef<HTMLDivElement>(null);
  const still = useReducedMotion();
  useEffect(() => {
    if (still || !window.matchMedia("(pointer: fine)").matches) return;
    let frame = 0;
    const move = (event: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const x = event.clientX / window.innerWidth - 0.5;
        if (front.current) front.current.style.transform = `translate3d(${(-x * 14).toFixed(1)}px, 0, 0) scale(1.012)`;
      });
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
    };
  }, [still]);
  const cover = "absolute inset-0 bg-cover bg-no-repeat";
  return (
    <div aria-hidden className={cx("no-print pointer-events-none absolute inset-x-0 top-0 overflow-hidden transition-opacity duration-700", quiet ? "h-[430px] opacity-55" : "h-[640px] opacity-100")}
      style={{ maskImage: `linear-gradient(#000 ${quiet ? "18%" : "52%"}, transparent 97%)` }}>
      <div className={cx(cover, "bg-[url(/scene/landscape-small.webp)] bg-[62%_0] md:bg-[url(/scene/landscape.webp)] md:bg-[60%_12%]")} />
      <div ref={front} className={cx(cover, "bg-[url(/scene/foreground-small.webp)] bg-[62%_0] transition-transform duration-500 ease-out md:bg-[url(/scene/foreground.webp)] md:bg-[60%_12%]")} />
      {/* Darkens the side that carries text. */}
      <div className="absolute inset-0 bg-[linear-gradient(90deg,rgb(18_11_27/0.92),rgb(18_11_27/0.74)_36%,transparent_60%)] max-md:bg-[linear-gradient(rgb(18_11_27/0.45),rgb(18_11_27/0.72))]" />
      <div className="absolute inset-x-0 top-0 h-28 bg-gradient-to-b from-midnight/70 to-transparent" />
      {!quiet && <Petals />}
    </div>
  );
}
