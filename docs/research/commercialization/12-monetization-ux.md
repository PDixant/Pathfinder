# 12. Monetization UX

Copy below is draft text. No interface was changed.

## 1. Rules

1. Nothing that works today shows a lock.
2. Pro appears where it answers a question the person already has, and in Settings. Nowhere else.
3. One mention per place. Dismissed means gone for good in that place.
4. Never during a scan, while writing, or in an error.
5. A failure is never dressed up as a reason to buy.
6. Price, currency, period and "tax may be added" sit next to every buy button.
7. Leaving is as easy as joining.

## 2. Where Pro appears

| Place | Current code | What is added | When |
|---|---|---|---|
| Settings, Account and Pro | `ui/src/screens/settings/catalog.ts:35 (TABS)` | Plan, sign in, what Pro does | Always, by choice |
| Settings, Runs and alerts | same file, `runs` category | One line under the schedule: "These run while Pathfinder is open. Cloud Watch keeps looking when it is closed." | Always, quiet |
| Jobs, after a long gap | `ui/src/screens/Jobs.tsx` | "Pathfinder was closed for 4 days. Next time, get an alert when a job appears." with "How Cloud Watch works" | Gap over 48 hours, at most once a month, can be turned off |
| Connections, AI | `ui/src/screens/settings/connections.tsx` | From M8: "Pathfinder AI, included in Pro" listed **after** own key and Ollama | Always |
| Help, How Pathfinder works | `ui/src/screens/HowPathfinderWorks.tsx` | A section on what is local and what is cloud | Always |

Not in the sidebar, not on job rows, not in Applications, not at export, not in the welcome steps (`ui/src/components/Welcome.tsx`). One line there must still change when cloud code ships, because it says "Everything stays on this computer" (`ui/src/components/Welcome.tsx:249`). Suggested: "Everything stays on this computer unless you turn on something that says otherwise."

## 3. States and copy

| State | Trigger | Message | Main action | Second action |
|---|---|---|---|---|
| Signed out | no session | "Pathfinder works without an account. Sign in only if you want Cloud Watch." | Sign in | Learn more |
| Free, signed in | plan free | "You are on Free. Everything on this computer stays free." | See Pro | none |
| Compare | opened by choice | Two columns; Free first and complete | "Pro monthly, C$14, renews every month" | "90 days, C$36, does not renew" |
| Opening checkout | pressed | "Opening your browser to pay. Your card details never reach Pathfinder." | none | Cancel |
| Confirming | returned from payment | "Confirming your payment. This usually takes a few seconds." | none | none |
| Still confirming | 60 seconds | "Your bank is taking longer. You can close this; we will email you." | Check again | Get help |
| Active | plan active | "Pro is on. Next charge C$14 on 3 March." | Manage billing | none |
| Pass active | live grant | "Pro until 14 May. It ends by itself." | Add 90 days | none |
| Ending | cancel set | "Pro ends on 3 March. Your jobs and notes stay." | Keep Pro | none |
| Payment problem | `past_due` | "Your card was declined. Pro stays on until 21 March." | Update card | none |
| Ended | lapse | "Pro has ended. Everything you saved is still here." | Start again | none |
| Near an AI limit | 80% used | "24 of 30 tailored resumes used. Resets 3 March." | none | Use my own key |
| At the limit | 429 | "You have used this month's 30. They reset on 3 March." | Use my own key | none |
| Offline | no network | "You are offline. Your alerts still go to your phone or email." | none | none |
| Our fault | 5xx | "Cloud Watch is having trouble. This is our side, and your plan is fine." | Try again | Status page |
| Feature paused | 503 | "Included AI is paused until tomorrow." | Use my own key | none |
| Old app | 426 | "Update Pathfinder to keep using Cloud Watch. Everything else works as before." | Update | none |
| Suspended | 403 | "Your cloud account is paused. Reply to our email or contact us." | Contact | none |
| Delete account | requested | "This deletes your cloud account. Jobs, notes and files on this computer are not touched." | Delete account | Keep it |

Signs of trouble are told apart by the API's `code` ([03](03-security-and-entitlements.md)), never by guessing from a failed request.

```mermaid
stateDiagram-v2
  [*] --> SignedOut
  SignedOut --> Free: sign in
  Free --> Confirming: checkout done
  Confirming --> Pro: server says so
  Confirming --> Free: payment failed
  Pro --> Ending: cancel
  Ending --> Pro: resume
  Ending --> Free: period ends
  Pro --> CardProblem: renewal failed
  CardProblem --> Pro: card fixed
  CardProblem --> Free: 7 days pass
  note right of Free: every local feature works in every state
```

## 4. Flows

**Upgrade:** Settings, Account and Pro; See Pro; choose; the browser opens the account page; sign in if needed; hosted checkout; return page; the app notices within a minute and offers to set up a watch. The return page links back to the app but does not depend on it.

**First minutes of Cloud Watch:** "Choose what Pathfinder should look for while this computer is off." The titles, places and words that would be sent are shown, all editable, none sent before the person presses Start. Then: "We watch Greenhouse, Ashby and Lever boards. Other companies are read when you open the app."

**Cancel:** Manage billing; portal; Cancel; done. One optional question afterwards: "Did you find a job?" If yes: "Congratulations." and nothing to buy.

**Limit on watches after Pro ends:** they are listed as paused, with export and delete.

## 5. Design system and accessibility

- Reuse the existing `Modal`, `meter`, `badge`, `alert` and button components and the Kanso variables. No new colors, no gradient "Pro" badge, no countdown.
- Plan state is text first; color only repeats it.
- Changing states announce themselves politely through a live region; failures that need action use an alert.
- After checkout or a dialog, focus returns to where it was.
- Works at 1000 by 640, at 200% zoom and by keyboard only, in light and dark, in every theme. The browser gate gets these cases.
- Prices come from the server, so the app never shows an old one. Offline it says "See current prices online".

## 6. The extension

Shows only: saved, already tracked, Pathfinder not found, needs an update. No price, no upsell.

## 7. Test with people first

Five current users, before any code: show the compare screen and the away-alert setup as drawings. Ask what they think leaves their computer. If more than one gets it wrong, fix the words first.
