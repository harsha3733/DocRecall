import { useEffect, useState } from "react";

const listOf = new Intl.ListFormat("en-GB");
const MAX_PLACES = 4;

function Countdown({ from }) {
  const [left, setLeft] = useState(from);
  useEffect(() => {
    const timer = setInterval(() => setLeft((seconds) => Math.max(seconds - 1, 0)), 1000);
    return () => clearInterval(timer);
  }, []);
  return `The free AI model is busy. This continues in ${left} seconds`;
}

function describeTool({ tool, argument }, earlier, title) {
  const usedBefore = (name) => earlier.some((event) => event.type === "tool" && event.tool === name);
  if (tool === "calculator") return `Working out ${argument}`;
  if (tool === "web_lookup") return `${usedBefore("search_pdf") ? "Not enough there. " : ""}Searching the web for “${argument}”`;
  return usedBefore("search_pdf") ? `Looking again, for “${argument}”` : `Searching ${title} for “${argument}”`;
}

function describeFound({ tool, places }) {
  if (tool === "calculator") return "Writing the answer";
  if (places.length === 0) return "Nothing new there. Deciding what to do next";
  const shown = places.slice(0, MAX_PLACES);
  if (places.length > MAX_PLACES) shown.push(`${places.length - MAX_PLACES} more`);
  const label = tool === "web_lookup" ? "" : places.length === 1 ? "page " : "pages ";
  return `Reading ${label}${listOf.format(shown)}`;
}

/** What the agent is doing, in plain words. Every line is a real event sent by docrecall/agent.py. */
export default function Steps({ events, title }) {
  // A wait matters only while it lasts
  const isWait = (event) => event.type === "waiting" || event.type === "waking";
  const shown = events.filter((event, i) => !isWait(event) || i === events.length - 1);
  return (
    <ol className="steps" role="list" aria-live="polite">
      <li>Reading your question</li>
      {shown.map((event, i) => (
        <li key={i}>
          {event.type === "waking" && "The free server was asleep. Waking it up, about 30 seconds"}
          {event.type === "waiting" && <Countdown key={events.length} from={event.seconds} />}
          {event.type === "tool" && describeTool(event, shown.slice(0, i), title)}
          {event.type === "found" && describeFound(event)}
        </li>
      ))}
    </ol>
  );
}
