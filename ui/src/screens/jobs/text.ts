export const tidy = (text: string) => text.replace(/[ \t ]{2,}/g, " ").replace(/\n{3,}/g, "\n\n").trim();
