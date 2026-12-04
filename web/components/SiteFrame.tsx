import { en, repo, type Route } from "../content/site";
import { Brand, Icon } from "./ui";
const navigation: [Route, string][] = [
  ["features", "Features"],
  ["showcase", "Showcase"],
  ["pricing", "Pricing"],
  ["documentation", "Docs"],
];
export function Header({
  action,
}: {
  action: { href: string; label: string };
}) {
  return (
    <header className="mast">
      <div className="shell mastInner">
        <Brand />
        <nav className="deskNav" aria-label="Main navigation">
          {navigation.map(([route, name]) => (
            <a key={route} href={"/" + route + "/"}>
              {name}
            </a>
          ))}
        </nav>
        <a className="get" href={action.href}>
          {action.label} <Icon name="arrow" size={16} />
        </a>
        <details className="mobileNav">
          <summary aria-label="Main menu">
            <Icon name="menu" />
          </summary>
          <nav aria-label="Mobile navigation">
            {navigation.map(([route, name]) => (
              <a key={route} href={"/" + route + "/"}>
                {name}
              </a>
            ))}
            <a href="/download/">Download</a>
          </nav>
        </details>
      </div>
    </header>
  );
}
export function Footer() {
  return (
    <footer>
      <div className="shell footerGrid">
        <div>
          <Brand />
          <p>Your Autonomous 3D Artist.</p>
        </div>
        <nav aria-label="Product links">
          <strong>Product</strong>
          {(["features", "showcase", "pricing", "download"] as const).map(
            (r) => (
              <a key={r} href={"/" + r + "/"}>
                {en.pages[r].title}
              </a>
            ),
          )}
        </nav>
        <nav aria-label="Resources">
          <strong>Resources</strong>
          {(["documentation", "faq", "changelog", "contact"] as const).map(
            (r) => (
              <a key={r} href={"/" + r + "/"}>
                {r === "faq" ? "FAQ" : en.pages[r].title}
              </a>
            ),
          )}
        </nav>
        <div>
          <strong>Development</strong>
          <a className="inlineLink" href={repo}>
            GitHub <Icon name="external" size={14} />
          </a>
          <p>Blender extension · v0.9.0</p>
        </div>
      </div>
    </footer>
  );
}
