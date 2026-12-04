import type { ReactNode } from "react";

const paths = {
  arrow: "M5 12h14m-5-5 5 5-5 5",
  external: "M6 18 18 6M7 6h11v11",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  menu: "M3 7h18M3 12h18M3 17h18",
  cube: "m12 2 9 5v10l-9 5-9-5V7l9-5Zm-9 5 9 5 9-5m-9 5v10",
  layers: "m12 3 10 5-10 5L2 8l10-5Zm-9 9 9 5 9-5m-18 4 9 5 9-5",
  aperture:
    "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM8 3l5 9M17 4l-5 9m9-3H11m6 11-5-9m-6 8 5-9M3 14h10",
  scan: "M3 8V3h5m8 0h5v5m0 8v5h-5m-8 0H3v-5m1-4s3-5 8-5 8 5 8 5-3 5-8 5-8-5-8-5Zm10 0a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z",
  branch:
    "M6 5v14m0-6h4c5 0 7-3 7-7m-8-2a3 3 0 1 1-6 0 3 3 0 1 1 6 0Zm0 16a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM20 4a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
  expand: "M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5",
  book: "M12 5c-4-2-7-2-10-1v15c3-1 6-1 10 1 4-2 7-2 10-1V4c-3-1-6-1-10 1Zm0 0v15",
  check: "m4 12 5 5 11-11",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  sliders: "M4 6h5m4 0h7M4 12h10m4 0h2M4 18h2m4 0h10M9 4v4m5 2v4M6 16v4",
  plus: "M12 4v16M4 12h16",
  close: "m5 5 14 14M19 5 5 19",
  code: "m8 6-6 6 6 6m8-12 6 6-6 6",
  photo: "M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4",
};
export type IconName = keyof typeof paths;
export function Icon({ name, size = 19 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.55"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}
export function Brand() {
  return (
    <a href="/" className="brand" aria-label="Agama AI home">
      <span className="mark" aria-hidden="true" />
      <span>
        Agama <b>AI</b>
      </span>
    </a>
  );
}
export function Button({
  href,
  children,
  secondary = false,
  icon = "arrow",
}: {
  href: string;
  children: ReactNode;
  secondary?: boolean;
  icon?: IconName;
}) {
  return (
    <a href={href} className={"btn " + (secondary ? "secondary" : "primary")}>
      {children}
      <Icon name={icon} size={16} />
    </a>
  );
}
export function Kicker({ children }: { children: ReactNode }) {
  return (
    <p className="kicker">
      <i aria-hidden="true" />
      {children}
    </p>
  );
}
export function PageTitle({
  label,
  title,
  intro,
}: {
  label: string;
  title: string;
  intro: string;
}) {
  return (
    <div className="pageTitle">
      <Kicker>{label}</Kicker>
      <h1>{title}</h1>
      <p>{intro}</p>
    </div>
  );
}
export function TextLink({
  href,
  children,
}: {
  href: string;
  children: ReactNode;
}) {
  return (
    <a className="textLink" href={href}>
      {children}
      <Icon name={href.startsWith("http") ? "external" : "arrow"} size={16} />
    </a>
  );
}
