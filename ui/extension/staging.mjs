// Makes a test copy of the extension that can connect to one hosted account service, and to no other.
//   node staging.mjs OUT --api https://account.example --issuer https://name.authkit.app --client client_...
// These are addresses and a public name. The extension has no secret, so there is nothing else to give it.
import { cp, readFile, writeFile, rm } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));

export async function make(out, { api, issuer, client }) {
  const plain = (value, name) => {
    const u = new URL(value);
    if (u.protocol !== 'https:' || u.username || u.password || u.port || u.pathname !== '/' || u.search || u.hash || !u.hostname.includes('.')) throw new Error(`${name} must be a plain https address`);
    return u.hostname;
  };
  const host = plain(api, 'api'), signIn = plain(issuer, 'issuer');
  if (!signIn.endsWith('.authkit.app')) throw new Error('issuer must be on authkit.app');
  if (!/^client_\w{3,80}$/.test(client ?? '')) throw new Error('client must be a public client ID');
  const to = resolve(out);
  if (`${HERE}/`.startsWith(`${to}/`) || to.startsWith(`${HERE}/`)) throw new Error('choose a folder outside the extension');
  await rm(join(to, 'lib'), { recursive: true, force: true });
  for (const name of ['icons', 'lib', 'list.html', 'list.js', 'popup.html', 'popup.js', 'style.css']) await cp(join(HERE, name), join(to, name), { recursive: true });
  const settings = { api: `https://${host}`, issuer: `https://${signIn}`, client };
  await writeFile(join(to, 'lib', 'service.js'), `// Made by staging.mjs.\nexport const DEFAULTS = ${JSON.stringify(settings)};\nexport const HOSTS = ${JSON.stringify([host])};\n`);
  const m = JSON.parse(await readFile(join(HERE, 'manifest.json'), 'utf8'));
  m.name = 'Pathfinder Beta: save a job (staging)';
  m.optional_host_permissions = [`https://${host}/*`, `https://${signIn}/*`]; // narrower than the original: these two only
  m.content_security_policy.extension_pages = m.content_security_policy.extension_pages.replace(/connect-src [^;]+/, `connect-src https://${host} https://${signIn}`);
  await writeFile(join(to, 'manifest.json'), `${JSON.stringify(m, null, 2)}\n`);
  return m;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [out, ...rest] = process.argv.slice(2);
  const given = Object.fromEntries(rest.flatMap((x, i) => (x.startsWith('--') ? [[x.slice(2), rest[i + 1]]] : [])));
  try {
    if (!out || !given.api || !given.issuer) throw new Error('usage: node staging.mjs OUT --api URL --issuer URL --client ID');
    await make(out, given);
    console.log(`Made ${resolve(out)}. Chrome: Extensions, Developer mode, Load unpacked.`);
  } catch (error) { console.error(error.message); process.exitCode = 1; }
}
