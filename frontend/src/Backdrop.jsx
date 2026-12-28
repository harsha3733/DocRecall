import { useEffect } from "react";

const LENGTH = 9000; // enough characters to fill a large screen

/** The passages behind the page. They are nearly invisible until the cursor lights them. */
export default function Backdrop({ passages }) {
  useEffect(() => {
    // styles.css reads --x and --y for the light on the text and on every border
    const follow = (event) => {
      document.documentElement.style.setProperty("--x", `${event.clientX}px`);
      document.documentElement.style.setProperty("--y", `${event.clientY}px`);
    };
    window.addEventListener("pointermove", follow);
    return () => window.removeEventListener("pointermove", follow);
  }, []);

  const page = passages.join(" ").replace(/\s+/g, " ") + " ";
  const text = page.repeat(Math.ceil(LENGTH / page.length)).slice(0, LENGTH);
  return (
    <div className="backdrop" aria-hidden="true">
      <p>{text}</p>
      <p className="lit">{text}</p>
    </div>
  );
}
