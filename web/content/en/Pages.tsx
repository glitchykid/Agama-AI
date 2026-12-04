import { Button, Icon, Kicker, TextLink } from "../../components/ui";
import {
  features,
  guide,
  milestones,
  questions,
  repo,
  revision,
  source,
  type Route,
} from "../site";

export function Features() {
  return (
    <div className="featureList">
      {features.map((f) => (
        <article key={f.id} id={f.id}>
          <div className="iconTile">
            <Icon name={f.icon} size={26} />
          </div>
          <div>
            <h2>{f.title}</h2>
            <p>
              {f.text} {f.detail}
            </p>
            <TextLink href={guide(f.doc)}>Read the technical guide</TextLink>
          </div>
        </article>
      ))}
    </div>
  );
}
const studies = [
  {
    id: "dagger",
    name: "Fantasy dagger",
    type: "Offline demo",
    image: "dagger-studio.webp",
    alt: "Decorative blade with separate guard, grip and pommel",
    stats: "4 editable parts · 786 evaluated triangles",
    body: "The deterministic offline demo built these meshes using structured tools. The camera, backdrop and lighting were arranged for this editorial view.",
    doc: "addon/agama_ai/provider.py",
  },
  {
    id: "lamp",
    name: "Studio lamp",
    type: "Render Ready",
    image: "lamp-product.webp",
    alt: "Glazed four-part lamp in the Agama product studio",
    stats: "4 parts · 5,376 evaluated triangles",
    body: "The dimensional planner built the lamp. Render Ready framed the object, compared a lighting and camera adjustment, then rendered this still in Cycles.",
    doc: "tests/blender_render.py",
  },
  {
    id: "shelf",
    name: "Bridge shelf",
    type: "Visual inspection",
    image: "diagnostic-sheet.png",
    alt: "Front clay, side clay, material and wireframe diagnostic views of the shelf",
    stats: "4 orthographic views · 128 pixels per view",
    body: "The agent captured these views at a modeling checkpoint. Together with bounds and mesh measurements, they provide evidence for reviewing the current shape.",
    doc: "tests/blender_agent.py",
  },
] as const;
export function Showcase() {
  return (
    <>
      <nav className="anchors" aria-label="Showcase studies">
        {studies.map((s) => (
          <a href={"#" + s.id} key={s.id}>
            {s.name}
          </a>
        ))}
      </nav>
      <div className="studies">
        {studies.map((s) => (
          <article key={s.id} id={s.id}>
            <div className={"studyImage " + s.id}>
              <img
                loading="lazy"
                width={s.id === "shelf" ? 512 : 480}
                height={s.id === "shelf" ? 128 : 360}
                src={"/work/" + s.image}
                alt={s.alt}
              />
            </div>
            <div className="studyCopy">
              <Kicker>{s.type}</Kicker>
              <h2>{s.name}</h2>
              <p>{s.body}</p>
              <p className="mono">{s.stats}</p>
              <TextLink href={guide(s.doc)}>Inspect the source</TextLink>
            </div>
          </article>
        ))}
      </div>
    </>
  );
}
export function Pricing() {
  return (
    <div className="twoCols">
      <article className="panel">
        <Kicker>Available now</Kicker>
        <h2>Development build</h2>
        <p>
          Build the Blender extension from the repository and explore local
          workflows.
        </p>
        <ul>
          <li>Offline demonstration</li>
          <li>Editable geometry and local inspection</li>
          <li>Optional paired development server</li>
        </ul>
        <Button href="/download/">Get the build instructions</Button>
      </article>
      <article className="panel mutedPanel">
        <Kicker>Planned</Kicker>
        <h2>Hosted subscription</h2>
        <p>
          The planned service will provide hosted AI capabilities. Pricing,
          included usage and commercial availability are pending.
        </p>
        <p>
          A model provider you configure for development may charge for its own
          API calls.
        </p>
        <TextLink href="/changelog/">Follow development</TextLink>
      </article>
    </div>
  );
}
export function Download() {
  return (
    <div className="downloadGrid">
      <article className="panel downloadPanel">
        <Icon name="download" size={32} />
        <h2>Extension source</h2>
        <p className="mono">v0.9.0 · Blender 4.5 LTS</p>
        <p>
          Download the repository snapshot used for this pre-alpha. A packaged
          public release is pending distribution review.
        </p>
        <Button href={repo + "/archive/" + revision + ".zip"} icon="download">
          Download source ZIP
        </Button>
        <TextLink href={source}>Browse this revision</TextLink>
      </article>
      <div className="instructions">
        <h2>Build and install</h2>
        <ol>
          <li>
            <strong>Prepare your tools</strong>
            <p>
              Use Blender 4.5 LTS and Python 3.11 or newer. Extract the source
              ZIP and open a terminal in the repository root.
            </p>
          </li>
          <li>
            <strong>Build the extension</strong>
            <pre>
              <code>python scripts/check_blender.py --blender blender</code>
            </pre>
            <p>
              Use the full path to Blender if it is outside your PATH. The
              checked package is written to <code>dist/agama_ai-0.9.0.zip</code>
              .
            </p>
          </li>
          <li>
            <strong>Install in Blender</strong>
            <p>
              Open Edit → Preferences → Get Extensions → Install from Disk.
              Select the built extension ZIP.
            </p>
          </li>
          <li>
            <strong>Run the offline demo</strong>
            <p>
              Open the 3D Viewport sidebar with N, select Agama AI and click
              Generate in Object Mode.
            </p>
          </li>
        </ol>
      </div>
    </div>
  );
}
const guides = [
  [
    "Start here",
    "Installation and first run",
    "Build, validate and install the extension, then run the offline demo.",
    "README.md",
  ],
  [
    "Modeling",
    "Write a dimensional brief",
    "Declare parts, sizes and placement. Follow the blockout, inspection and repair loop.",
    "docs/autonomous-modeling.md",
  ],
  [
    "Preparation",
    "Prepare a game asset",
    "Set mesh and UV budgets, bake PBR maps and verify exported files.",
    "docs/game-ready.md",
  ],
  [
    "Presentation",
    "Render a studio still",
    "Set up a camera, surface finish and lighting for an editable presentation.",
    "docs/render-ready.md",
  ],
  [
    "Review",
    "Share diagnostic views",
    "Choose the checkpoint and explicitly opt in to sharing reference images.",
    "docs/visual-review.md",
  ],
  [
    "Integration",
    "Pair the development server",
    "Configure a provider, set budgets and connect the extension to loopback.",
    "backend/README.md",
  ],
  [
    "Learning",
    "Review a modeling skill",
    "Evaluate, publish and roll back a private skill revision.",
    "docs/skill-evolution.md",
  ],
] as const;
export function Docs() {
  return (
    <div className="docGrid">
      {guides.map(([topic, title, body, file]) => (
        <a className="panel doc" key={file} href={guide(file)}>
          <small>{topic}</small>
          <h2>{title}</h2>
          <p>{body}</p>
          <Icon name="external" />
        </a>
      ))}
    </div>
  );
}
export function FAQ() {
  return (
    <div className="faq">
      {questions.map(([q, a]) => (
        <details key={q}>
          <summary>
            {q}
            <Icon name="plus" size={18} />
          </summary>
          <p>{a}</p>
        </details>
      ))}
    </div>
  );
}
export function Changelog() {
  return (
    <div className="log">
      <article>
        <span className="version">Site</span>
        <div>
          <h2>Commercial website preview</h2>
          <p>
            Explore the Blender showcase, browse technical guides and download
            the verified extension source.
          </p>
          <TextLink href="/showcase/">Explore the showcase</TextLink>
        </div>
      </article>
      {milestones.map(([v, t, d, f]) => (
        <article key={v}>
          <span className="version">v{v}</span>
          <div>
            <h2>{t}</h2>
            <p>{d}</p>
            <TextLink href={guide(f)}>Milestone details</TextLink>
          </div>
        </article>
      ))}
    </div>
  );
}
export function Contact() {
  return (
    <div className="twoCols">
      <article className="panel">
        <Kicker>Public channel</Kicker>
        <h2>Project issues</h2>
        <p>
          Report a reproducible problem or suggest a feature. Include your
          Blender version, Agama version and the steps that led to the result.
        </p>
        <p>
          GitHub issues are public. Keep private assets, personal information
          and API keys out of reports.
        </p>
        <Button href={repo + "/issues"} icon="external">
          Open issue tracker
        </Button>
      </article>
      <article className="panel mutedPanel">
        <Kicker>Product help</Kicker>
        <h2>Before you file</h2>
        <p>
          For setup, pairing and supported workflows, start with the guides and
          frequently asked questions.
        </p>
        <TextLink href="/documentation/">Read documentation</TextLink>
        <TextLink href="/faq/">Browse FAQ</TextLink>
      </article>
    </div>
  );
}
export const pages: Record<Route, () => React.ReactNode> = {
  features: Features,
  showcase: Showcase,
  pricing: Pricing,
  download: Download,
  documentation: Docs,
  faq: FAQ,
  changelog: Changelog,
  contact: Contact,
};
