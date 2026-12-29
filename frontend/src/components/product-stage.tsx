import { type ReactNode, useEffect, useRef, useState } from "react";

/** Where each callout's line ends on the still image, in percent. */
const STILL_ANCHORS = { cup: [80, 62], band: [58, 9], cushion: [31, 65] } as const;
type Anchor = keyof typeof STILL_ANCHORS;
const CALLOUTS: { anchor: Anchor; from: [number, number]; style: React.CSSProperties }[] = [
  { anchor: "cup", from: [82, 98], style: { right: "-2%", bottom: "-10%" } },
  { anchor: "band", from: [86, 5], style: { right: "-2%", top: "-3%" } },
  { anchor: "cushion", from: [14, 97], style: { left: "-3%", bottom: "-8%" } },
];

/**
 * The product on the landing page. It starts as a still image and becomes a
 * live 3D scene on larger screens. The still stays when motion is reduced,
 * WebGL is missing, data saving is on, or the scene fails to load.
 */
export function ProductStage({ callouts }: { callouts?: ReactNode[] }) {
  const stage = useRef<HTMLDivElement>(null);
  const lines = useRef<Partial<Record<Anchor, SVGLineElement | null>>>({});
  const [live, setLive] = useState(false);

  useEffect(() => {
    // Effects never run on the server. This keeps three.js out of its bundle.
    if (import.meta.env.SSR) return;
    const host = stage.current;
    const saveData = (navigator as { connection?: { saveData?: boolean } }).connection?.saveData;
    if (
      !host ||
      saveData ||
      !window.matchMedia("(min-width: 60.01rem) and (prefers-reduced-motion: no-preference)")
        .matches
    )
      return;
    let stop = false;
    let cleanup = () => {};

    void import("@/components/headphones-model")
      .then((media) => {
        if (stop) return;
        const canvas = document.createElement("canvas");
        canvas.setAttribute("aria-hidden", "true");
        canvas.style.opacity = "0";
        const renderer = new media.WebGLRenderer({ canvas, antialias: true, alpha: true });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        const { scene, camera, model, environment } = media.buildScene(renderer, media.GRAPHITE);
        host.prepend(canvas);

        const resize = () => renderer.setSize(host.clientWidth, host.clientHeight, false);
        const sizes = new ResizeObserver(resize);
        sizes.observe(host);
        resize();

        let frame = 0;
        let visible = true;
        const pointer = { x: 0, y: 0 };
        const eased = { x: 0, y: 0 };
        const move = (event: PointerEvent) => {
          pointer.x = event.clientX / window.innerWidth - 0.5;
          pointer.y = event.clientY / window.innerHeight - 0.5;
        };
        const started = performance.now();
        const draw = (now: number) => {
          eased.x += (pointer.x - eased.x) * 0.05;
          eased.y += (pointer.y - eased.y) * 0.05;
          const t = (now - started) / 1000;
          model.rotation.set(
            media.POSE.x + eased.y * 0.25,
            media.POSE.y + Math.sin(t * 0.45) * 0.16 + eased.x * 0.4,
            0,
          );
          model.updateMatrixWorld();
          for (const name of Object.keys(STILL_ANCHORS) as Anchor[]) {
            const point = media.ANCHORS[name]
              .clone()
              .applyMatrix4(model.matrixWorld)
              .project(camera);
            lines.current[name]?.setAttribute("x2", `${(point.x + 1) * 50}%`);
            lines.current[name]?.setAttribute("y2", `${(1 - point.y) * 50}%`);
          }
          renderer.render(scene, camera);
          frame = visible && !document.hidden ? requestAnimationFrame(draw) : 0;
        };
        const resume = () => {
          if (!frame && visible && !document.hidden) frame = requestAnimationFrame(draw);
        };
        const watcher = new IntersectionObserver(([entry]) => {
          visible = entry?.isIntersecting ?? true;
          resume();
        });
        watcher.observe(host);
        window.addEventListener("pointermove", move, { passive: true });
        document.addEventListener("visibilitychange", resume);
        frame = requestAnimationFrame((now) => {
          draw(now);
          canvas.style.opacity = "1";
          setLive(true);
        });

        cleanup = () => {
          cancelAnimationFrame(frame);
          sizes.disconnect();
          watcher.disconnect();
          window.removeEventListener("pointermove", move);
          document.removeEventListener("visibilitychange", resume);
          scene.traverse((item) => {
            const mesh = item as { geometry?: { dispose(): void }; material?: { dispose(): void } };
            mesh.geometry?.dispose();
            mesh.material?.dispose();
          });
          environment.dispose();
          renderer.dispose();
          canvas.remove();
        };
      })
      .catch((error: unknown) => console.warn("The 3D scene is unavailable.", error));

    return () => {
      stop = true;
      cleanup();
    };
  }, []);

  return (
    <div className="stage-wrap">
      <div className="stage" ref={stage}>
        <img
          src="/media/headphones-graphite.webp"
          width={1200}
          height={1200}
          alt="Graphite over-ear headphones, a rendered sample product"
          style={{ opacity: live ? 0 : 1 }}
        />
        {callouts && (
          <svg aria-hidden="true">
            {CALLOUTS.map(({ anchor, from }) => (
              <line
                key={anchor}
                ref={(element) => {
                  lines.current[anchor] = element;
                }}
                x1={`${from[0]}%`}
                y1={`${from[1]}%`}
                x2={`${STILL_ANCHORS[anchor][0]}%`}
                y2={`${STILL_ANCHORS[anchor][1]}%`}
              />
            ))}
          </svg>
        )}
      </div>
      {callouts && (
        <ul className="callouts">
          {CALLOUTS.map(({ anchor, style }, index) => (
            <li key={anchor} style={style}>
              {callouts[index]}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
