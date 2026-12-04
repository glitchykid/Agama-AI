"use client";
import { useState } from "react";
import { Icon } from "./ui";
const views = [
  {
    name: "Studio",
    file: "dagger-studio.webp",
    alt: "Studio-lit decorative dagger from the four-part Agama Blender demo",
  },
  {
    name: "Topology",
    file: "dagger-topology.webp",
    alt: "Topology presentation of the same editable decorative dagger",
  },
] as const;
export function Viewer() {
  const [view, setView] = useState(0);
  return (
    <figure className="viewer">
      <div className="viewerBar">
        <span>
          <Icon name="cube" size={15} /> Asset viewport
        </span>
        <div role="group" aria-label="Dagger view">
          {views.map((v, i) => (
            <button
              key={v.name}
              type="button"
              onClick={() => setView(i)}
              aria-pressed={view === i}
            >
              {v.name}
            </button>
          ))}
        </div>
      </div>
      <div className="artStage">
        <img
          src={"/work/" + views[view].file}
          alt={views[view].alt}
          width="1320"
          height="990"
          fetchPriority="high"
        />
        <span className="cross tl" />
        <span className="cross tr" />
        <span className="cross bl" />
        <span className="cross br" />
      </div>
      <figcaption>
        <div>
          <small>OFFLINE DEMO</small>
          <strong>Fantasy dagger</strong>
        </div>
        <a
          href="/showcase/#dagger"
          aria-label="View fantasy dagger in the showcase"
        >
          <Icon name="expand" size={18} />
        </a>
      </figcaption>
    </figure>
  );
}
