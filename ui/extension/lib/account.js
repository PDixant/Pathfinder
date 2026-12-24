// The optional connection to a Pathfinder account. Off until the person presses Connect, which asks Chrome for permission then.
//
// Sign-in happens on the sign-in service's own page (authorization code with PKCE). This extension has no secret, and its sign-in may do
// one thing: add a job to the person's inbox. It cannot read the account, the inbox or anything on the computer.
// The keys stay in the extension's own storage, which web pages cannot reach, and never go into a list, an export or a message.

import { DEFAULTS, HOSTS } from './service.js';

export { DEFAULTS };
const RESOURCE = 'https://api.pathfinder.test'; // a name both services know, not an address to visit
const KEY = 'pathfinder.account', SENT = 'pathfinder.sent';
const SAY = {
  not_in_plan: 'Your account does not include saving from the browser. The job is still in your list here.',
  no_account: 'Sign in to Pathfinder Beta on your computer once, then try again.',
  account_suspended: 'Your account is paused. The job is still in your list here.',
  inbox_full: 'Your account is holding 500 jobs. Open Pathfinder on your computer to bring them in.',
  slow_down: 'That was a lot at once. Try again in a while.',
};

export class AccountProblem extends Error {}

const b64 = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const random = (n) => b64(crypto.getRandomValues(new Uint8Array(n)));

// https on the sign-in service's domain or at a named account service, or this computer. The manifest allows nothing else either.
export function serviceUrl(value) {
  let u;
  try { u = new URL(String(value).trim()); } catch { throw new AccountProblem('This is not a web address.'); }
  const ok = (u.protocol === 'http:' && u.hostname === '127.0.0.1') || (u.protocol === 'https:' && (u.hostname.endsWith('.authkit.app') || HOSTS.includes(u.hostname)));
  if (!ok || u.username || u.password || u.search || u.hash) throw new AccountProblem('This address is not one this version can connect to.');
  return u.href.replace(/\/+$/, '');
}

export function createAccount({ area = chrome.storage.local, locks = navigator.locks, web = (...a) => fetch(...a), browser = chrome } = {}) {
  const load = async () => (await area.get(KEY))[KEY] ?? null;
  const save = (value) => (value ? area.set({ [KEY]: value }) : area.remove(KEY));

  async function ask(url, options = {}) {
    let r;
    try { r = await web(url, { ...options, redirect: 'error', credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', signal: AbortSignal.timeout(20_000) }); }
    catch { throw new AccountProblem('Couldn’t reach your account. The job is still in your list here.'); }
    let body = {};
    try { body = await r.json(); } catch { /* an empty or unreadable answer: the status decides */ }
    return { status: r.status, body: body && typeof body === 'object' ? body : {} };
  }

  async function provider(issuer) {
    const { status, body } = await ask(`${issuer}/.well-known/openid-configuration`);
    const same = (u) => { try { return new URL(u).origin === new URL(issuer).origin; } catch { return false; } };
    if (status !== 200 || String(body.issuer).replace(/\/+$/, '') !== issuer || !same(body.authorization_endpoint) || !same(body.token_endpoint)) throw new AccountProblem('The sign-in service is not set up correctly.');
    return body;
  }

  const form = (fields) => ({ method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams(fields).toString() });
  const keep = (state, t) => ({ ...state, access: t.access_token, until: Date.now() + Math.min(Number(t.expires_in) || 0, 3600) * 1000 - 30_000, renew: t.refresh_token ?? state.renew });

  // One renewal at a time over all open pages: the renewing key works once, and a second use can end the sign-in.
  const token = () => locks.request(KEY, async () => {
    const state = await load();
    if (!state) throw new AccountProblem('Not connected.');
    if (state.access && Date.now() < state.until) return state;
    if (!state.renew) { await save(null); throw new AccountProblem('Connect your account again.'); }
    const { status, body } = await ask(state.tokenUrl, form({ grant_type: 'refresh_token', client_id: state.client, refresh_token: state.renew }));
    if (status === 200 && body.access_token) { const next = keep(state, body); await save(next); return next; }
    if (body.error === 'invalid_grant') { await save(null); throw new AccountProblem('Connect your account again.'); }
    throw new AccountProblem('The sign-in service isn’t answering right now. The job is still in your list here.');
  });

  return {
    connected: async () => Boolean(await load()),
    sent: async () => new Set((await area.get(SENT))[SENT] ?? []),

    // Call this first thing in a click: Chrome only asks for permission then.
    async connect(settings = DEFAULTS) {
      const api = serviceUrl(settings.api), issuer = serviceUrl(settings.issuer), client = String(settings.client).trim();
      if (!/^[\w-]{3,80}$/.test(client)) throw new AccountProblem('The client ID has unexpected characters.');
      const origins = [...new Set([api, issuer].map((u) => `${new URL(u).protocol}//${new URL(u).hostname}/*`))];
      if (!await browser.permissions.request({ permissions: ['identity'], origins })) throw new AccountProblem('Chrome was not allowed to connect, so nothing changed.');
      const p = await provider(issuer), verifier = random(48), state = random(24), back = browser.identity.getRedirectURL();
      const challenge = b64(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))));
      const url = `${p.authorization_endpoint}?${new URLSearchParams({ response_type: 'code', client_id: client, redirect_uri: back, scope: 'openid offline_access', prompt: 'consent', resource: RESOURCE, state, code_challenge: challenge, code_challenge_method: 'S256' })}`;
      let answer;
      try { answer = new URL(await browser.identity.launchWebAuthFlow({ url, interactive: true })); } catch { throw new AccountProblem('Sign-in was closed before it finished.'); }
      const got = answer.searchParams;
      if (`${answer.origin}${answer.pathname}` !== back || got.get('state') !== state || !got.get('code') || (got.has('iss') && got.get('iss') !== p.issuer)) throw new AccountProblem('Sign-in didn’t finish. Try again.');
      const { status, body } = await ask(p.token_endpoint, form({ grant_type: 'authorization_code', client_id: client, code: got.get('code'), redirect_uri: back, code_verifier: verifier }));
      if (status !== 200 || !body.access_token) throw new AccountProblem('Sign-in didn’t finish. Try again.');
      await browser.storage?.local?.setAccessLevel?.({ accessLevel: 'TRUSTED_CONTEXTS' });
      await save(keep({ api, client, tokenUrl: p.token_endpoint, revokeUrl: p.revocation_endpoint ?? null }, body));
    },

    // Works offline too. Takes the permissions back as well.
    async disconnect() {
      const state = await load();
      await save(null);
      await area.remove(SENT);
      if (state?.revokeUrl && state.renew) await ask(state.revokeUrl, form({ token: state.renew, client_id: state.client })).catch(() => {});
      await browser.permissions.remove({ permissions: ['identity'], origins: ['http://127.0.0.1/*', 'https://*.authkit.app/*'] }).catch(() => {});
    },

    // Sends the address and title of one job. Company and notes stay here. Sending the same job twice is one job there.
    async send(job) {
      let r;
      for (const last of [false, true]) {
        const state = await token();
        r = await ask(`${state.api}/v1/inbox`, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${state.access}` }, body: JSON.stringify({ url: job.url, title: job.title }) });
        if (r.status !== 401 || last) break;
        await locks.request(KEY, async () => { const now = await load(); if (now?.access === state.access) await save({ ...now, until: 0 }); });
      }
      if (r.status !== 201) throw new AccountProblem(SAY[r.body.code] ?? 'Your account couldn’t take this job. It is still in your list here.');
      await locks.request(SENT, async () => { const ids = (await area.get(SENT))[SENT] ?? []; await area.set({ [SENT]: [...new Set([...ids, job.id])].slice(-4000) }); });
    },
  };
}
