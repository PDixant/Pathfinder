import { NAV } from "../nav";

/** Stub for the Help guide. The full How Pathfinder works page is a later phase. */
export function HowPathfinderWorks() {
  return (
    <>
      <header className="page-head">
        <h1>{NAV.how}</h1>
        <p className="lede">
          Pathfinder reads company job boards, lists your matches, and never applies or sends mail for you.
          A longer in-app guide is coming. Until then, Help can still report a problem or suggest a feature.
        </p>
      </header>
    </>
  );
}
