import { NAV } from "../nav";
import { go } from "../router";

const CARDS = [
  { n: "1", title: "It reads job boards", text: "Each run reads the boards of the companies you watch." },
  { n: "2", title: "It keeps what fits", text: "To review prioritizes clear matches. Close matches also shows older roles, uncertain evidence and exclusions." },
  { n: "3", title: "You check Google", text: "Your saved Google searches find jobs boards miss." },
  { n: "4", title: "You apply on their site", text: "Mark applied here so follow-ups work. Pathfinder never submits an application." },
  { n: "5", title: "You send from your mail", text: "Outreach drafts; your mail app sends. Pathfinder never sends mail." },
];

/** How Pathfinder works, inside Help. */
export function HowPathfinderWorks() {
  return (
    <>
      <header className="page-head">
        <h1>{NAV.how}</h1>
        <p className="lede">
          Pathfinder reads company job boards, lists your matches, and never applies or sends mail for you.
        </p>
      </header>
      <ol className="how-cards">
        {CARDS.map((card) => (
          <li key={card.n} className="card how-card">
            <span className="how-num">{card.n}</span>
            <h2>{card.title}</h2>
            <p>{card.text}</p>
          </li>
        ))}
      </ol>
      <p className="hint">
        Report a problem and Check for updates are under Help in the sidebar. Suggest a feature and Support Pathfinder sit just below it.
        {" "}
        <button type="button" className="text-button" onClick={() => go("jobs")}>Open Jobs</button>
      </p>
    </>
  );
}
