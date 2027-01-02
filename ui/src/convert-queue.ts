/** The quota check and the queue must count the same jobs, in selection order. */
export function newConversions<T extends { key: string }>(
  jobs: readonly T[], active: string | null, waiting: ReadonlySet<string>,
): T[] {
  const seen = new Set<string>();
  return jobs.filter(({ key }) => {
    if (key === active || waiting.has(key) || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
