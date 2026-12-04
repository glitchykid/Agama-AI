import { Button, Kicker } from "../components/ui";
export default function NotFound() {
  return (
    <div className="shell interior">
      <Kicker>404</Kicker>
      <h1>Page not found.</h1>
      <p>This address is unavailable.</p>
      <Button href="/">Back to home</Button>
    </div>
  );
}
