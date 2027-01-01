import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
// Kanso's three typefaces: a display serif for ceremony, a geometric sans for the interface, a mono for codes.
import "@fontsource/instrument-serif/latin-400.css";
import "@fontsource/jost/latin-400.css";
import "@fontsource/jost/latin-500.css";
import "@fontsource/geist-mono/latin-400.css";
// Typefaces for the Sandhyā and Utthāna themes. The browser only loads them when that theme is on.
import "@fontsource-variable/mona-sans/wdth.css";
import "@fontsource/monaspace-neon/latin-400.css";
import "@fontsource/monaspace-neon/extra-400.css"; // arrows, math signs and letters such as č, in a file of their own since 6.0
import "@fontsource-variable/plus-jakarta-sans/wght.css";
// Dhruva's typeface, IBM Plex (SIL Open Font License), also loaded only when that theme is on.
import "@fontsource-variable/ibm-plex-sans/wght.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
// Ujās's typefaces, Anek Gujarati and Martian Mono (SIL Open Font License), also loaded only when that theme is on.
import "@fontsource-variable/anek-gujarati/standard.css";
import "@fontsource-variable/martian-mono/standard.css";
import "./tokens.css";
import "./styles.css";
import { App } from "./App";

const client = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true, staleTime: 5_000 } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
