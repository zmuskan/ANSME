import { useNavigate } from "@tanstack/react-router";
import { type PointerEvent, useCallback, useEffect, useRef, useState } from "react";
import { Status } from "@/components/primitives";
import { TopBar } from "@/components/shell";
import type { Listing } from "./listing";
import type { LampScene } from "./scene";

type Mode = "still" | "live" | "flat";

/** Pointer travel, in pixels, that turns a click into a drag. */
const DRAG = 6;

/**
 * The lamp and the listing under it. It starts as a still image. The 3D scene
 * replaces it unless motion is reduced, data saving is on or WebGL is missing.
 * The list of needs works in every mode, with a mouse, a finger or a keyboard.
 */
export function LampHero({
  listing,
  children,
  onOpenSample,
}: {
  listing: Listing;
  children: React.ReactNode;
  onOpenSample: () => void;
}) {
  const navigate = useNavigate();
  const root = useRef<HTMLElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const scene = useRef<LampScene | null>(null);
  const press = useRef<{ x: number; y: number; dragged: boolean } | null>(null);
  const [mode, setMode] = useState<Mode>("still");
  const [active, setActive] = useState<number | null>(0);
  const [read, setRead] = useState<ReadonlySet<number>>(new Set([0]));
  const [lit, setLit] = useState(true);
  const [day, setDay] = useState(false);

  const show = useCallback((index: number | null) => {
    setActive(index);
    if (index !== null) setRead((seen) => new Set(seen).add(index));
  }, []);

  useEffect(() => {
    // Effects never run on the server. This keeps three.js out of its bundle.
    if (import.meta.env.SSR) return;
    const element = canvas.current!;
    const box = stage.current!;
    const connection = (navigator as { connection?: { saveData?: boolean } }).connection;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (still.matches || connection?.saveData) {
      setMode("flat");
      return;
    }
    let stop = false;
    let cleanup = () => {};
    void import("./scene")
      .then(({ createLampScene }) =>
        createLampScene({ canvas: element, listing, onRead: show, onSwitch: setLit }),
      )
      .then((lamp) => {
        if (stop) return lamp.dispose();
        scene.current = lamp;
        const resize = () => lamp.resize(box.clientWidth, box.clientHeight);
        const sizes = new ResizeObserver(resize);
        sizes.observe(box);
        const watcher = new IntersectionObserver(([entry]) =>
          lamp.setVisible(entry?.isIntersecting ?? true),
        );
        watcher.observe(box);
        const scroll = () => {
          const section = root.current!;
          const range = section.offsetHeight - window.innerHeight;
          const pinned = window.matchMedia("(min-width: 60rem)").matches && range > 100;
          const progress = pinned ? Math.max(0, -section.getBoundingClientRect().top) / range : 0;
          lamp.scrollTo(progress * 1.15);
          section.style.setProperty("--scroll", String(Math.min(1, progress)));
          setDay(progress > 0.42);
        };
        const lost = (event: Event) => {
          event.preventDefault();
          setMode("flat");
        };
        const wake = () => lamp.wake();
        window.addEventListener("scroll", scroll, { passive: true });
        window.addEventListener("resize", scroll);
        document.addEventListener("visibilitychange", wake);
        element.addEventListener("webglcontextlost", lost);
        resize();
        scroll();
        setMode("live");
        cleanup = () => {
          sizes.disconnect();
          watcher.disconnect();
          window.removeEventListener("scroll", scroll);
          window.removeEventListener("resize", scroll);
          document.removeEventListener("visibilitychange", wake);
          element.removeEventListener("webglcontextlost", lost);
          scene.current = null;
          lamp.dispose();
        };
      })
      .catch((error: unknown) => {
        console.warn("The 3D scene is unavailable.", error);
        if (!stop) setMode("flat");
      });
    return () => {
      stop = true;
      cleanup();
    };
  }, [listing, show]);

  function move(event: PointerEvent<HTMLCanvasElement>) {
    const lamp = scene.current;
    if (!lamp) return;
    const held = press.current;
    if (held) {
      const across = event.clientX - held.x;
      if (held.dragged || Math.hypot(across, event.clientY - held.y) > DRAG) {
        held.dragged = true;
        lamp.turn(-across * 0.004);
        held.x = event.clientX;
        held.y = event.clientY;
      }
      return;
    }
    if (event.pointerType !== "mouse") return;
    const switching = lamp.overShade(event.clientX, event.clientY);
    event.currentTarget.style.cursor = switching ? "pointer" : "grab";
    if (!switching) lamp.point(event.clientX, event.clientY);
  }

  function release(event: PointerEvent<HTMLCanvasElement>) {
    const held = press.current;
    press.current = null;
    const lamp = scene.current;
    if (!held || held.dragged || !lamp) return;
    if (lamp.overShade(event.clientX, event.clientY)) lamp.toggle();
    else lamp.point(event.clientX, event.clientY);
  }

  const open = mode === "flat" || day;
  const finding = active === null ? null : listing.findings[active]!;
  return (
    <section className={`lamp-hero ${mode}`} ref={root}>
      <div className="pin">
        <div className={`over ${day ? "light" : "dark"}`}>
          <TopBar nav={false} />
        </div>
        <div className="stage" ref={stage}>
          <picture>
            <source media="(max-width: 59.99rem)" srcSet="/media/hero-narrow.webp" />
            <img
              src="/media/hero.webp"
              alt="An orange desk lamp shining on a printed product listing. The line “Light output: 470 lm” is highlighted and marked with a cross."
              fetchPriority="high"
            />
          </picture>
          <canvas
            ref={canvas}
            aria-hidden="true"
            onPointerDown={(event) => {
              press.current = { x: event.clientX, y: event.clientY, dragged: false };
              if (event.pointerType === "mouse")
                event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={move}
            onPointerUp={release}
            onPointerCancel={() => (press.current = null)}
          />
        </div>
        <div className="wrap copy dark">
          <h1>Hold the listing up to the light.</h1>
          {children}
          <div className="btn-row">
            <button
              type="button"
              className="btn primary"
              onClick={() => void navigate({ to: "/workspace" })}
            >
              Check a product page
            </button>
            <button type="button" className="link" onClick={onOpenSample}>
              See this lamp's full result
            </button>
          </div>
        </div>
        <div className={`reader ${day ? "light" : "dark"}`}>
          <div className="wrap">
            <div className="says" aria-live="polite">
              {!lit && !open ? (
                <p>The lamp is off. Click the shade, or pick a need, to switch it on.</p>
              ) : finding ? (
                <>
                  <Status status={finding.status} />
                  <p>
                    {finding.text ? (
                      <q className="quote">{finding.text}</q>
                    ) : (
                      "Nothing on the page answers this."
                    )}
                  </p>
                </>
              ) : (
                <p>There's nothing to check where the light is now.</p>
              )}
              {mode === "live" && !day && (
                <p className="how">
                  <span className="mouse">
                    Move the light over the page. Drag to look around. Click the shade to switch it
                    off.
                  </span>
                  <span className="touch">Tap a need or a line on the page.</span>
                </p>
              )}
            </div>
            <ul aria-label="What this buyer needs">
              {listing.findings.map((item, index) => (
                <li key={item.need}>
                  <button
                    type="button"
                    aria-pressed={active === index}
                    onClick={() => {
                      show(index);
                      scene.current?.aim(index);
                    }}
                  >
                    <span className={`dot ${open || read.has(index) ? item.status : ""}`} />
                    {item.need}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
