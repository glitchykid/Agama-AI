import { en, features } from "../site";
import { Button, Icon, Kicker, TextLink } from "../../components/ui";
import { Viewer } from "../../components/Viewer";
export default function Home() {
  return (
    <>
      <section className="heroBand">
        <div className="shell hero">
          <div className="heroCopy">
            <Kicker>
              {en.hero.lead}
              <span className="separator">/</span>Pre-alpha v0.9
            </Kicker>
            <h1>
              {en.hero.title.map((word) => (
                <span className="headlineLine" key={word}>
                  {word}{" "}
                </span>
              ))}
              <em>{en.hero.accent}</em>
            </h1>
            <p className="lead">{en.hero.intro}</p>
            <div className="actions">
              <Button href="/download/" icon="download">
                Get the extension
              </Button>
              <Button href="/showcase/" secondary>
                Explore showcase
              </Button>
            </div>
          </div>
          <Viewer />
        </div>
      </section>
      <div className="specBand">
        <div className="shell specs">
          <span>
            <Icon name="cube" />
            Blender 4.5 LTS
          </span>
          <span>
            <Icon name="layers" />
            Editable geometry
          </span>
          <span>
            <Icon name="sliders" />
            Local tool execution
          </span>
        </div>
      </div>
      <section className="shell section">
        <div className="sectionHead">
          <div>
            <Kicker>Capabilities</Kicker>
            <h2>
              Inside the workflow<span>.</span>
            </h2>
          </div>
          <TextLink href="/features/">All features</TextLink>
        </div>
        <div className="featureGrid">
          {features.slice(0, 3).map((f) => (
            <a key={f.id} className="featureCard" href={"/features/#" + f.id}>
              <Icon name={f.icon} size={27} />
              <h3>{f.title}</h3>
              <p>{f.text}</p>
              <span className="cornerArrow">
                <Icon name="external" size={16} />
              </span>
            </a>
          ))}
        </div>
        <div className="wideFeatures">
          {features.slice(3).map((f) => (
            <a key={f.id} href={"/features/#" + f.id}>
              <Icon name={f.icon} size={24} />
              <div>
                <h3>{f.title}</h3>
                <p>{f.text}</p>
              </div>
            </a>
          ))}
        </div>
      </section>
      <section className="shell section studioFeature">
        <img
          src="/work/lamp-product.webp"
          alt="Four-part desk lamp rendered by Agama in Cycles"
          width="480"
          height="360"
          loading="lazy"
        />
        <div>
          <Kicker>From the showcase</Kicker>
          <h2>
            Studio lamp<span>.</span>
          </h2>
          <p>
            A four-part dimensional brief, an editable studio scene and a final
            Cycles render. See the result alongside its measured geometry.
          </p>
          <TextLink href="/showcase/#lamp">View the study</TextLink>
        </div>
      </section>
    </>
  );
}
