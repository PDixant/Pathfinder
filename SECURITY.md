# Security

## Reporting a problem

If you find a security problem in Pathfinder, for example a way for a job posting or website to run code,
read your files or reach your keys, please don't open a public issue. Report it privately instead:

- On GitHub, open the repository's **Security** tab and choose **Report a vulnerability**, or
- Message [Dixant Patel on LinkedIn](https://www.linkedin.com/in/dixantpatel).

Say what you found and how to make it happen. You'll get a reply within a week, and credit in the fix if you'd like it.

## How Pathfinder keeps your things private

- **Everything stays on your computer.** Your settings, companies, tracker, resumes and database live in your
  Pathfinder folder and are never uploaded. Git ignores all of them, so they can't be published by accident.
- **Keys** go in your computer's password store (Windows Credential Manager, macOS Keychain, or a Linux secret
  service). Without one, Pathfinder asks before saving a key in `.env`, a file only your account can read.
- **Websites:** Pathfinder only reads public websites, and refuses addresses on your own network.
- **Links:** posting, company and help links open only `http` and `https` addresses. Other stored values stay
  on the record and are shown as text.
- **The local app** listens on this computer only. Another website cannot use your app token, and the window
  loads its own scripts and styles.
- **Claude** sees a posting, your resume and `about_me.md` only when you turn on AI help, after you agree, and
  postings are marked as untrusted text so instructions inside them aren't followed. Tailored LaTeX is checked
  before a PDF is built.
- **Ollama** may run on this computer over HTTP. An Ollama or ntfy address on another computer must use HTTPS
  and cannot include a user name or password. Before anything goes to an Ollama on another computer, Pathfinder
  names that computer and asks for your OK.
- **Phone alerts** send the new matches' titles, companies and a link to ntfy.sh, or the ntfy server you set.
  Anyone who knows the topic can read them, so keep it hard to guess.
- **PDFs** are built with LaTeX's shell commands off, in a temporary folder, with a time limit. That is not a
  sandbox: a resume with commands yours doesn't use is kept aside for you to read instead of being built.
- **Usage log:** allowlisted product events can stay on this computer for Analytics. Pathfinder does not send
  those events, the app token, or other keys to Amplitude or another analytics service.
- **Problem reports** are filled in for you to read before you submit them on GitHub, with keys, passwords and
  your user name taken out. Pathfinder never sends a problem report by itself.
