// English is the launch locale. Add another dictionary with this shape before enabling its routes.
export const repo = "https://github.com/glitchykid/Agama-AI";
export const revision =
  "6db53b2d038dcf8530fbd3f3572602665feeac933999c5b339e846c11dd8d489";
export const source = repo + "/tree/" + revision;
export const guide = (file: string) => repo + "/blob/" + revision + "/" + file;
export const routes = [
  "features",
  "showcase",
  "pricing",
  "download",
  "documentation",
  "faq",
  "changelog",
  "contact",
] as const;
export type Route = (typeof routes)[number];
type Entry = { title: string; intro: string };
type Dictionary = {
  locale: string;
  headerAction: { href: string; label: string };
  pages: Record<Route, Entry>;
  hero: {
    lead: string;
    title: readonly string[];
    accent: string;
    intro: string;
  };
};
export const en = {
  locale: "en",
  headerAction:
    process.env.AGAMA_ACCOUNTS_ENABLED === "1"
      ? { href: "/account/", label: "Your account" }
      : { href: "/download/", label: "Get the extension" },
  pages: {
    features: {
      title: "Features",
      intro:
        "Follow a prop from its first blockout to an editable mesh, a checked export or a presentation render.",
    },
    showcase: {
      title: "Showcase",
      intro:
        "Explore real Blender geometry, studio renders and inspection views from Agama’s development builds.",
    },
    pricing: {
      title: "Pricing",
      intro:
        "Agama is in pre-alpha. You can build the development extension today. Hosted subscription plans are still being defined.",
    },
    download: {
      title: "Download",
      intro:
        "Build the verified development extension from source and install it in Blender 4.5 LTS.",
    },
    documentation: {
      title: "Documentation",
      intro:
        "Start with the offline demo, then choose the modeling, preparation or rendering workflow that fits your project.",
    },
    faq: {
      title: "Frequently asked questions",
      intro:
        "Answers about the extension, its development status and your Blender assets.",
    },
    changelog: {
      title: "Changelog",
      intro: "A record of implemented milestones and the checks behind them.",
    },
    contact: {
      title: "Contact",
      intro: "Reach the project through its public GitHub issue tracker.",
    },
  },
  hero: {
    lead: "Blender extension",
    title: ["Your", "Autonomous"],
    accent: "3D Artist.",
    intro:
      "Turn a brief into editable Blender geometry. Agama plans, models, inspects and refines each asset with real modeling tools.",
  },
} satisfies Dictionary;
export const features = [
  {
    id: "modeling",
    icon: "cube",
    title: "Autonomous modeling",
    text: "Build editable geometry in stages. The agent plans a blockout, inspects real dimensions and refines individual parts.",
    detail:
      "A dimensional planner runs locally. Free-text planning uses a configured model through the development server.",
    doc: "docs/autonomous-modeling.md",
  },
  {
    id: "game",
    icon: "layers",
    title: "Game Ready",
    text: "Set a triangle budget, prepare UVs and bake PBR maps. Check the asset again after export.",
    detail:
      "Prepare LODs and collision meshes, then reimport FBX, glTF and GLB for validation. Unity and Unreal profiles have Blender-side checks.",
    doc: "docs/game-ready.md",
  },
  {
    id: "render",
    icon: "aperture",
    title: "Render Ready",
    text: "Light, frame and render a prop in an editable studio scene. Keep the model, camera and materials within reach.",
    detail:
      "Create a still or a turntable and compare a bounded adjustment to lighting, finish and composition.",
    doc: "docs/render-ready.md",
  },
  {
    id: "vision",
    icon: "scan",
    title: "Visual inspection",
    text: "Compare diagnostic views and reference silhouettes alongside measured geometry.",
    detail:
      "Reference sharing is opt-in. Visual findings guide the agent together with deterministic geometry checks.",
    doc: "docs/visual-review.md",
  },
  {
    id: "skills",
    icon: "branch",
    title: "Skill evolution",
    text: "Reuse reviewed modeling sequences and combine approved skills for a new task.",
    detail:
      "Private skills need separate consent, isolated Blender evaluation and developer approval before the agent can use them.",
    doc: "docs/skill-evolution.md",
  },
] as const;
export const questions = [
  [
    "What can I try today?",
    "Build the pre-alpha extension from the linked source. The offline demo produces a four-part decorative prop. A local development server adds dimensional briefs and iterative modeling.",
  ],
  [
    "Can I edit the generated model?",
    "Yes. Parts are Blender objects with editable geometry. You can inspect the mesh, change materials and keep editing after disabling the extension.",
  ],
  [
    "Do I need a paid model or a specific GPU?",
    "The offline demo and deterministic dimensional planner require no paid model. Free-text and multimodal planning need a configured provider. Local rendering performance depends on your scene and hardware.",
  ],
  [
    "What leaves my computer?",
    "The offline demo runs locally. In connected modes the development service receives your brief and selected measurements. Sharing diagnostic images or references requires a separate choice. Provider credentials stay on the server.",
  ],
  [
    "Which Blender versions are verified?",
    "The compatibility baseline is Blender 4.5 LTS. Integration tests have run on Blender 4.5.16 on Windows and Linux. Other versions and macOS need separate verification.",
  ],
  [
    "When can I subscribe?",
    "Plans, quotas and prices are pending. Paid subscriptions are not yet available.",
  ],
  [
    "Does Agama train on my models?",
    "Private experience and skill discovery require explicit consent. Reviewed strategies can be reused within the owner’s library. The current system does not train model weights.",
  ],
] as const;
export const milestones = [
  [
    "0.9.0",
    "Skill evolution",
    "Discover private, parameterized tool sequences, compare revisions in an isolated Blender worker and roll back a published skill.",
    "docs/skill-evolution.md",
  ],
  [
    "0.8.0",
    "Experience memory",
    "Store opt-in task evidence in PostgreSQL and retrieve the owner’s reviewed strategies.",
    "docs/experience-memory.md",
  ],
  [
    "0.7.0",
    "Render Ready",
    "Create editable studio presentations, compare preview measurements and render a still or turntable.",
    "docs/render-ready.md",
  ],
  [
    "0.6.0",
    "Game Ready",
    "Prepare static props, bake textures and validate exports by reimporting them into Blender.",
    "docs/game-ready.md",
  ],
  [
    "0.5.0",
    "Self-correction",
    "Evaluate local repairs, keep passing geometry and roll back regressions.",
    "docs/self-correction.md",
  ],
  [
    "0.4.0",
    "Visual intelligence",
    "Add multi-view diagnostics, silhouette comparison and optional multimodal critique.",
    "docs/visual-review.md",
  ],
  [
    "0.3.0",
    "Autonomous modeling",
    "Use multi-stage decisions and measurements in a bounded agent loop.",
    "docs/autonomous-modeling.md",
  ],
  [
    "0.2.0",
    "AI backend",
    "Connect the extension to a paired planning service with a validated command contract.",
    "backend/README.md",
  ],
  [
    "0.1.0",
    "Product foundation",
    "Install the extension and generate the deterministic decorative dagger in Blender.",
    "README.md",
  ],
] as const;
