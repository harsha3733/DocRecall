import { useEffect, useRef } from "react";
import { startPages } from "./pages";

/** The book pages drifting behind everything. What they do depends on the mood: calm, working or answered. */
export default function Backdrop({ mood, lit, pageCount }) {
  const canvas = useRef(null);
  const pages = useRef(null);

  useEffect(() => {
    pages.current = startPages(canvas.current);
    // styles.css reads --x and --y for the light on the big headlines
    const follow = (event) => {
      document.documentElement.style.setProperty("--x", `${event.clientX}px`);
      document.documentElement.style.setProperty("--y", `${event.clientY}px`);
      pages.current.point(event.clientX, event.clientY);
    };
    window.addEventListener("pointermove", follow);
    return () => {
      window.removeEventListener("pointermove", follow);
      pages.current.stop();
    };
  }, []);

  useEffect(() => pages.current.show({ mood, lit, pageCount }));

  return <canvas className="backdrop" ref={canvas} aria-hidden="true" />;
}
